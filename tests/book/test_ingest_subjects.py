"""All-subjects ingest pieces with structural fixtures only (opaque ids and placeholder text,
no textbook content): subject ids, the class -> subject -> unit tree, maths exercise numbering,
superscripts, page figures, subject-aware tools and the book routes."""

import json
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

from app.book import booktree
from app.book.exercises import _Parser
from app.book.extract import join_spans
from app.book.ingest import book_id, subject_key
from app.config import ROOT, load_settings
from app.main import create_app
from app.security.ratelimit import default_limiter

from ..helpers import ORIGIN, sign_up


def test_subject_names_and_book_ids():
    assert subject_key("Maths") == "maths" and subject_key("mathematics") == "maths"
    assert subject_key("social science") == "social"
    with pytest.raises(ValueError):
        subject_key("cooking")
    assert book_id(9, "en", None, "maths") == "c09-mat-en"
    assert book_id(6, "ta", 2, "science") == "c06-sci-ta-t2"
    assert book_id(8, "en", None) == "c08-sci-en"  # the old default stays


def _structure(tmp, bid, klass, subject, medium="en", term=None, units=2):
    d = tmp / "book" / bid
    d.mkdir(parents=True)
    doc = {"book_id": bid, "class": klass, "medium": medium, "term": term, "subject": subject,
           "units": [{"no": n, "title": f"Placeholder unit {n}", "printed_page": 10 * n,
                      "sections": [{"id": f"{bid}-{n}.1", "no": f"{n}.1", "title": "Placeholder section",
                                    "printed_page": 10 * n + 1}]} for n in range(1, units + 1)]}
    (d / "structure.json").write_text(json.dumps(doc), encoding="utf-8")


def test_booktree_is_keyed_class_subject_unit_and_keeps_books_not_parsed_here(tmp_path):
    _structure(tmp_path, "c09-mat-en", 9, "maths", units=3)
    (tmp_path / "booktree.json").write_text(json.dumps({"books": [
        {"book_id": "c09-sci-en", "class": 9, "medium": "en", "term": None, "subject": "science",
         "units": [{"no": 1, "title": "Placeholder science unit", "page": 1, "sections": []}]}]}), encoding="utf-8")
    tree = booktree.write(tmp_path)
    assert set(tree["classes"]["9"]) == {"maths", "science"}
    unit = tree["classes"]["9"]["maths"]["units"]["2"]["en"]
    assert unit == {"no": 2, "term": None, "book_id": "c09-mat-en", "title": "Placeholder unit 2", "page": 20,
                    "sections": [{"id": "c09-mat-en-2.1", "no": "2.1", "title": "Placeholder section", "page": 21}]}
    text = json.dumps(tree)
    assert "text" not in json.loads(text)["classes"]["9"]["maths"]["units"]["1"]["en"]  # titles and pages only
    t = booktree.BookTree(tmp_path)
    assert t.subjects(9) == ["science", "maths"]
    assert [u["no"] for _b, u in t.units(9, subject="maths")] == [1, 2, 3]
    m = t.map_text(9, subject="maths")
    assert m.startswith("Class 9 Maths, 3 units: 1 Placeholder unit 1;")
    assert "Social Science (book coming soon)" in m and "Science," in m


def test_maths_exercise_sets_are_numbered_by_unit_and_set():
    p = _Parser("c09-mat-en")
    p.page = 40
    for line in ["Exercise 2.3", "1. placeholder sum one", "(i) placeholder part", "2. placeholder sum two",
                 "Exercise 2.4", "1. placeholder sum three", "2.5 Placeholder Section",
                 "1. not a question any more"]:
        p.line(line)
    p.finish()
    unit = p.units[0]
    assert unit["unit_no"] == 2
    assert [(x["part_no"], x["title"], len(x["questions"])) for x in unit["parts"]] == [
        (3, "Exercise 2.3", 2), (4, "Exercise 2.4", 1)]
    assert unit["parts"][0]["questions"][0]["text"] == "placeholder sum one (i) placeholder part"


def test_superscripts_are_written_with_a_caret():
    spans = [{"text": "a", "flags": 0}, {"text": "2", "flags": 1}, {"text": " + b", "flags": 0},
             {"text": "3", "flags": 1}, {"text": " note ", "flags": 0}, {"text": "*", "flags": 1}]
    assert join_spans(spans) == "a^2 + b^3 note *"


def test_page_figures_skip_text_panels_and_margins(tmp_path):
    import fitz

    from app.book.figures import extract_figures, figures_for

    doc = fitz.open()
    page = doc.new_page(width=600, height=800)
    page.draw_rect(fitz.Rect(100, 200, 300, 400), color=(0, 0, 1), fill=(0.8, 0.8, 1))  # a drawing
    page.draw_rect(fitz.Rect(20, 5, 580, 40), color=(0, 0, 0), fill=(0.9, 0.9, 0.9))   # a header band
    box = fitz.Rect(320, 450, 580, 700)
    page.draw_rect(box, color=(0, 0, 0))
    page.insert_textbox(box, "placeholder words " * 60, fontsize=8)  # a text panel
    pdf = tmp_path / "x.pdf"
    doc.save(pdf)
    out = extract_figures(pdf, "c09-mat-en", {0: 7}, out_dir=tmp_path / "figures", log=lambda *_: None)
    assert [(f["page"], f["n"]) for f in out["figures"]] == [(7, 1)]
    assert (tmp_path / "figures" / "c09-mat-en" / "7-1.webp").stat().st_size > 100
    assert figures_for("c09-mat-en", 7, tmp_path / "figures") == [{"page": 7, "n": 1, "file": "7-1.webp"}]


# ---- tools ------------------------------------------------------------------------------------
def _tools(tmp_path, klass=9):
    from app.voice.tools import Tools

    settings = load_settings({"DB_PATH": str(tmp_path / "app.db"), "LOG_DIR": str(tmp_path / "logs")})
    return Tools(settings, NS(id=None, klass=klass, medium="english", display_name="Test", talk_language="tanglish"))


def test_a_subject_with_no_book_is_coming_soon(tmp_path):
    tools = _tools(tmp_path)
    out = tools.call("list_units", {"subject": "social"})
    if tools.tree.classes("social"):
        pytest.skip("a social science book is present here")
    assert out["found"] is False and out["coming_soon"] and "general knowledge" in out["note"]
    assert tools.call("search_book", {"query": "placeholder", "subject": "social"})["coming_soon"]
    assert tools.call("list_units", {"subject": "science"})["subject"] == "science"  # back to science


def test_book_map_lists_subjects_and_the_units_of_the_subject_discussed(tmp_path):
    tools = _tools(tmp_path)
    text = tools.book_map()
    assert "25 units" in text and "subjects:" in text
    assert "Maths" in text


def test_tool_declarations_carry_the_subject():
    from app.voice.tools import TOOLS

    for name in ("list_units", "open_unit", "open_topic", "search_book", "get_page", "find_exercise"):
        assert "subject" in next(t for t in TOOLS if t[0] == name)[2]


# ---- routes -------------------------------------------------------------------------------------
@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("KT_NO_DOTENV", "1")
    monkeypatch.setenv("KT_NO_WARMUP", "1")
    default_limiter.reset()
    app = create_app(load_settings({"DATA_DIR": str(ROOT / "data"), "LOG_DIR": str(tmp_path / "logs"),
                                    "DB_PATH": str(tmp_path / "state" / "app.db")}))
    return sign_up(TestClient(app), klass=9, medium="english")


def test_book_units_lists_every_unit_including_those_without_a_pack(client):
    body = client.get("/api/book/units", headers=ORIGIN).json()
    assert body["class"] == 9 and body["subject"] == "science"
    assert [u["unit_no"] for u in body["units"]] == list(range(1, 26))
    assert any(u["has_pack"] for u in body["units"])
    assert {s["subject"]: s["available"] for s in body["subjects"]}["science"] is True
    assert client.get("/api/book/units?class=10", headers=ORIGIN).status_code == 403
    assert client.get("/api/book/units?subject=cooking", headers=ORIGIN).status_code == 400
    lower = client.get("/api/book/units?class=8", headers=ORIGIN).json()
    assert lower["class"] == 8 and lower["units"]


def test_figure_routes_check_class_and_names(client):
    assert client.get("/api/figures/c10-sci-en/1-1.webp", headers=ORIGIN).status_code == 403
    assert client.get("/api/figures/c09-sci-en/..%2F..%2Fsecret.webp", headers=ORIGIN).status_code == 404
    assert client.get("/api/figures/c09-sci-en/1-1.png", headers=ORIGIN).status_code == 404
    body = client.get("/api/figures?page=10", headers=ORIGIN).json()
    assert set(body) >= {"available", "figures"}


def test_answer_cards_get_the_figures_of_their_pages(tmp_path):
    from app.book.figures import card_figures

    _structure(tmp_path, "c08-sci-en", 8, "science")
    booktree.write(tmp_path)
    fig = tmp_path / "figures" / "c08-sci-en"
    fig.mkdir(parents=True)
    (fig / "index.json").write_text(json.dumps({"figures": [{"page": 12, "n": 1, "file": "12-1.webp"}]}),
                                    encoding="utf-8")
    assert card_figures([(8, "en", 12), (8, "en", 99)], tmp_path) == [
        {"url": "/api/figures/c08-sci-en/12-1.webp", "page": 12}]


needs_figures = pytest.mark.skipif(not (ROOT / "data" / "figures" / "c08-sci-en").exists(),
                                   reason="figures not built locally")


@needs_figures
def test_figures_built_from_the_real_book_are_served(client):
    index = json.loads((ROOT / "data" / "figures" / "c08-sci-en" / "index.json").read_text(encoding="utf-8"))
    page = index["figures"][0]["page"]
    body = client.get(f"/api/figures?class=8&page={page}&medium=en", headers=ORIGIN).json()
    assert body["available"] and body["figures"]
    res = client.get(body["figures"][0]["url"], headers=ORIGIN)
    assert res.status_code == 200 and res.headers["content-type"] == "image/webp"
