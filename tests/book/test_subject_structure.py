"""Heading rules of the Maths, Social Science, English and Tamil books (app/book/subjects.py) and
maths exercises by number, on small synthetic pages: placeholder words only, no textbook text."""

import json
from types import SimpleNamespace as NS

from app.book import exercises
from app.book.chunk import chunk_book
from app.book.subjects import build_subject_structure, merge_rows, report, tamil_number

W, H = 600.0, 850.0


def ln(text, y, size=12.0, bold=False, x=80.0, font="Body", width=None):
    w = width if width is not None else max(8.0, 0.5 * size * len(text))
    return {"text": text, "size": size, "bold": bold, "font": font + ("-Bold" if bold else ""),
            "bbox": [x, y, x + w, y + size * 1.2]}


def page(index, printed, lines, tamil=0.0):
    return {"index": index, "printed": printed, "width": W, "height": H, "lines": lines, "images": [],
            "boxes": [], "tables": [], "tamil_ratio": tamil, "chars": 0}


def body(y0, n=6, word="placeholder"):
    return [ln(f"{word} sentence number {i} runs on with several more ordinary words here.", y0 + 18 * i,
               width=430) for i in range(n)]


def build(pages, subject, klass=9, medium="en", term=None):
    bid = f"c{klass:02d}-x-{medium}"
    return build_subject_structure({"pages": pages}, klass=klass, term=term, medium=medium, book_id=bid,
                                   subject=subject)


# ---- maths -------------------------------------------------------------------------------------
def maths_pages():
    return [
        page(0, None, [ln("PLACEHOLDER CONTENTS", 60, 19, True)]),
        page(1, 1, [ln("1", 70, 62, True, x=120, width=30), ln("FIRST PLACEHOLDER", 130, 24, True, x=300),
                    ln("Learning Outcomes", 480, 13, True), ln("to know a placeholder idea well", 500),
                    ln("1.1 Introduction", 640, 15, True), *body(660, 4)]),
        page(2, 2, [ln("1.2 Placeholder Sets", 80, 15, True), *body(100, 5),
                    ln("1.2.1 Placeholder Kind", 220, 14, True), *body(240, 3),
                    ln("Example 1.1", 320, 13, True, x=110), ln("Solution", 340, 13, True),
                    ln("placeholder working line for the example.", 360),
                    ln("Exercise 1.1", 420, 15, True, x=300), ln("1.", 450, 14, x=86, width=10),
                    ln("Write the placeholder sets.", 451, x=114, width=200),
                    ln("(i) first part (ii) second part", 475, x=114, width=200),
                    ln("2.", 500, 13, x=86, width=10), ln("Find the placeholder.", 500, x=114, width=200)]),
        page(3, 3, [ln("1.3 Placeholder Operations", 80, 15, True), *body(100, 5)]),
        page(4, 4, [ln("2", 70, 62, True, x=120, width=30), ln("SECOND PLACEHOLDER", 130, 24, True, x=300),
                    ln("2.1 Introduction", 400, 15, True), *body(420, 5)]),
        page(5, 5, [ln("ANSWERS", 70, 26, True), ln("1. placeholder answer", 120)]),
    ]


def test_maths_units_from_chapter_numbers_and_sections_from_numbered_headings():
    s = build(maths_pages(), "maths")
    assert [(u["no"], u["title"], u["printed_page"]) for u in s["units"]] == [
        (1, "First Placeholder", 1), (2, "Second Placeholder", 4)]
    u1 = s["units"][0]
    assert [(x["no"], x["title"]) for x in u1["sections"]] == [
        ("1.1", "Introduction"), ("1.2", "Placeholder Sets"), ("1.3", "Placeholder Operations")]
    sec = u1["sections"][1]
    assert sec["id"] == "c9-mat-1.2" and sec["printed_page"] == 2
    types = [b["type"] for b in sec["blocks"]]
    assert "example" in types and "exercise" in types  # kept in the unit text
    assert any(b.get("subsection") == "1.2.1 Placeholder Kind" for b in sec["blocks"])
    assert not any("answer" in b["text"] for u in s["units"] for x in u["sections"] for b in x["blocks"])
    assert not any("Learning" in b["text"] for b in u1["sections"][0]["blocks"])
    ids = [x["id"] for u in s["units"] for x in u["sections"]]
    assert len(ids) == len(set(ids))
    chunks = chunk_book([x for u in s["units"] for x in u["sections"]], klass=9, subject="maths", medium="en")
    assert chunks and all(c["printed_page"] for c in chunks) and chunks[0]["id"].startswith("en-c9-mat-")
    r = report(s)
    assert r["units"] == 2 and r["empty_sections"] == []


def test_rows_join_pieces_with_powers_and_fractions():
    rows = merge_rows([ln("Factorise x", 300, 13, x=100, width=60), ln("2", 297, 8.6, x=161, width=5),
                       ln("+ 5x + 6", 300, 13, x=168, width=50)], W)
    assert [r["text"] for r in rows] == ["Factorise x^2 + 5x + 6"]
    frac = merge_rows([ln("between", 506, 12, x=300, width=50), ln("6", 499, 12, x=360, width=7),
                       ln("7", 513, 12, x=360, width=7), ln("and", 506, 12, x=375, width=20)], W)
    assert frac[0]["text"] == "between 6/7 and"
    two_lines = merge_rows([ln("first line of text", 100, x=80, width=300), ln("second line of text", 118, x=80,
                                                                                  width=300)], W)
    assert len(two_lines) == 2


# ---- social ------------------------------------------------------------------------------------
def test_social_parts_number_units_across_the_book_and_keep_the_printed_unit():
    pages = [
        page(0, None, [ln("HISTORY", 400, 36, True, x=240)]),
        page(1, 1, [ln("UNIT", 100, 20.8, True, x=113), ln("1", 130, 35, x=132, width=20),
                    ln("Placeholder Early Times", 101, 22, True, x=206), ln("Introduction", 320, 14, True),
                    *body(340, 4), ln("1.1 Placeholder Origins", 460, 14, True), *body(480, 5)]),
        page(2, 2, [ln("1.2", 100, 14, True, x=95, width=20), ln("Placeholder Enquiries", 100, 14, True, x=120),
                    ln("into the Past", 118, 14, True, x=132), *body(140, 6)]),
        page(3, None, [ln("GEOGRAPHY", 400, 36, True, x=240)]),
        page(4, 4, [ln("Unit - 1", 100, 23, True, x=113), ln("Placeholder Land", 140, 22, True, x=206),
                    ln("1.1 Placeholder Rocks", 300, 14, True), *body(320, 6)]),
    ]
    s = build(pages, "social")
    assert [u["title"] for u in s["units"]] == ["History 1: Placeholder Early Times", "Geography 1: Placeholder Land"]
    assert [u["no"] for u in s["units"]] == [1, 2]
    assert [x["title"] for x in s["units"][0]["sections"]] == [
        "Introduction", "Placeholder Origins", "Placeholder Enquiries into the Past"]
    assert s["units"][1]["sections"][0]["id"] == "c9-soc-2.1"
    assert s["units"][1]["sections"][0].get("printed_no") == "1.1"


# ---- english -----------------------------------------------------------------------------------
def test_english_parts_and_grammar_are_sections_of_their_unit():
    pages = [
        page(0, 1, [ln("Unit 1", 85, 17.8, True), ln("Prose", 101, 18, True, x=175),
                    ln("Placeholder Story One", 129, 18, True, x=196), *body(200, 6)]),
        page(1, 2, [ln("Grammar", 100, 14, True), ln("Placeholder Point", 125, 12, True), *body(150, 5)]),
        page(2, 3, [ln("Unit 1", 77, 17.8, True), ln("Poem", 93, 18, True, x=178),
                    ln("Placeholder Verse", 143, 18, True, x=195), *body(200, 5)]),
        page(3, 4, [ln("Unit 2", 85, 17.8, True), ln("Prose", 101, 18, True, x=175),
                    ln("Placeholder Story Two", 149, 16, True, x=198),
                    ln("Placeholder Author", 172, 16, x=313, font="Body-Italic"), *body(200, 6)]),
    ]
    s = build(pages, "english", medium="both")
    assert [u["no"] for u in s["units"]] == [1, 2]
    assert [(x["no"], x["title"], x.get("kind")) for x in s["units"][0]["sections"]] == [
        ("1.1", "Placeholder Story One (Prose)", "prose"), ("1.2", "Grammar: Placeholder Point", "grammar"),
        ("1.3", "Placeholder Verse (Poem)", "poem")]
    assert s["units"][0]["title"] == "Placeholder Story One / Placeholder Verse"
    assert s["units"][1]["sections"][0]["title"] == "Placeholder Story Two (Prose)"  # no author in it
    assert s["units"][1]["sections"][0]["id"] == "c9-eng-2.1"


# ---- tamil -------------------------------------------------------------------------------------
def test_tamil_iyal_theme_names_the_unit_and_each_part_is_a_section():
    T = 0.9
    pages = [
        page(0, 1, [ln("இயல்", 76, 16, True), ln("ஒன்று", 95, 16, True), ln("அமைப்பு", 67, 26.2, True, x=262),
                    ln("கற்றல் நோக்கங்கள்", 449, 16, True), ln("மாதிரி வரி ஒன்று இங்கே உள்ளது.", 490)], T),
        page(1, 2, [ln("கவிதைப் பேழை", 52, 14, True, x=291), ln("இயல்", 59, 24, True), ln("1", 96, 21, True, x=134),
                    ln("மாதிரிப் பாடல்", 74, 23.3, True, x=220), *body(200, 5, "மாதிரி")], T),
        page(2, 3, [ln("உரைநடை உலகம்", 42, 14, True, x=246), ln("இயல்", 51, 24, True), ln("1", 87, 21, True, x=134),
                    ln("மாதிரிக் கட்டுரை", 68, 27, True, x=231), *body(200, 6, "மாதிரி"),
                    ln("திறன் அறிவோம்", 700, 22, True)], T),
        page(3, 4, [ln("இயல்", 76, 16, True), ln("இரண்டு", 95, 16, True), ln("இரண்டாம் அமைப்பு", 67, 26, True, x=262),
                    ln("கற்றல் நோக்கங்கள்", 449, 16, True)], T),
        page(4, 5, [ln("கற்கண்டு", 39, 14, True, x=297), ln("இயல்", 49, 24, True), ln("2", 85, 21, True, x=134),
                    ln("மாதிரி இலக்கணம்", 68, 26, True, x=234), *body(200, 5, "மாதிரி")], T),
    ]
    s = build(pages, "tamil", medium="both")
    assert [(u["no"], u["title"]) for u in s["units"]] == [(1, "அமைப்பு"), (2, "இரண்டாம் அமைப்பு")]
    assert [(x["title"], x.get("kind")) for x in s["units"][0]["sections"]] == [
        ("மாதிரிப் பாடல் (கவிதைப் பேழை)", "poem"), ("மாதிரிக் கட்டுரை (உரைநடை உலகம்)", "prose")]
    assert s["units"][1]["sections"][0]["kind"] == "grammar"
    assert any(b["type"] == "exercise" for b in s["units"][0]["sections"][1]["blocks"])
    assert tamil_number("இ்ரண்டு") == 2 and tamil_number("மூன்று") == 3


# ---- maths exercises by number -----------------------------------------------------------------
def _exercise_book(tmp_path, medium="en"):
    folder = tmp_path / "exercises"
    folder.mkdir()
    doc = {"book_id": f"c09-mat-{medium}", "class": 9, "medium": medium, "term": None, "subject": "maths",
           "units": [{"unit_no": 2, "parts": [
               {"part_no": n, "title": f"Exercise 2.{n}", "kind": "answer", "options": [], "exercise": f"2.{n}",
                "questions": [{"q_no": q, "text": f"placeholder sum {n}.{q} (i) first (ii) second", "options": [],
                               "page": 40 + n, "parts": [{"part": "i", "text": "first"},
                                                         {"part": "ii", "text": "second"}]}
                              for q in range(1, 7)]} for n in (1, 2, 3)]}], "problems": []}
    (folder / f"c09-mat-{medium}.json").write_text(json.dumps(doc), encoding="utf-8")
    science = {**doc, "book_id": "c09-sci-en", "subject": "science",
               "units": [{"unit_no": 2, "parts": [{"part_no": 3, "title": "Answer briefly", "kind": "answer",
                                                   "options": [], "questions": [
                                                       {"q_no": 5, "text": "placeholder science question",
                                                        "options": [], "page": 9}]}]}]}
    (folder / "c09-sci-en.json").write_text(json.dumps(science), encoding="utf-8")
    return NS(data_dir=tmp_path)


def test_exercise_label_and_sum_number_find_the_sum_with_its_parts(tmp_path):
    settings = _exercise_book(tmp_path)
    assert exercises.exercise_label("2.3") == (2, 3) and exercises.exercise_label("Exercise 2.3") == (2, 3)
    assert exercises.exercise_label("ii") is None
    out = exercises.find_exercise(settings, 9, "en", q_no=5, subject="maths", exercise="2.3")
    assert out["found"] is True
    m = out["match"]
    assert (m["unit_no"], m["exercise"], m["q_no"], m["page"]) == (2, "2.3", 5, 43)
    assert m["question"].startswith("placeholder sum 3.5") and [p["part"] for p in m["parts"]] == ["i", "ii"]
    missing = exercises.find_exercise(settings, 9, "en", q_no=1, subject="maths", exercise="2.9")
    assert missing["found"] is False and missing["exercises"] == ["2.1", "2.2", "2.3"]
    # the science lookup by unit, part and number is unchanged
    sci = exercises.find_exercise(settings, 9, "en", unit_no=2, part=3, q_no=5)
    assert sci["found"] and sci["match"]["question"] == "placeholder science question"


def test_sub_parts_need_a_clean_run_of_numerals():
    assert [p["part"] for p in exercises.sub_parts("Find (i) one (ii) two (iii) three")] == ["i", "ii", "iii"]
    assert exercises.sub_parts("Find (ii) two only") == []


def test_language_books_serve_both_media(tmp_path):
    folder = tmp_path / "exercises"
    folder.mkdir()
    (folder / "c09-eng-both.json").write_text(json.dumps(
        {"book_id": "c09-eng-both", "class": 9, "medium": "both", "subject": "english", "units": []}),
        encoding="utf-8")
    assert [b["book_id"] for b in exercises.load_books(9, "ta", folder, "english")] == ["c09-eng-both"]
    assert exercises.load_books(9, "ta", folder, "science") == []


# ---- the committed book map: every subject of every class has real units ---------------------
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.book.booktree import SUBJECTS, BookTree  # noqa: E402
from app.config import ROOT, load_settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.security.ratelimit import default_limiter  # noqa: E402

from ..helpers import ORIGIN, sign_up  # noqa: E402


def test_the_committed_booktree_lists_units_for_every_subject_of_classes_6_to_10():
    tree = BookTree(ROOT / "data")
    for klass in range(6, 11):
        for subject in SUBJECTS:
            for medium in ("en", "ta"):
                units = tree.units(klass, medium, subject)
                assert units, (klass, subject, medium)
                assert all(u["title"] and u["page"] for _b, u in units), (klass, subject, medium)
        assert "coming soon" not in tree.map_text(klass, "en", "maths")


@pytest.mark.parametrize("klass,medium", [(6, "tamil"), (7, "english"), (8, "tamil"), (9, "english"), (10, "tamil")])
def test_book_units_route_lists_every_subject_for_the_students_class(tmp_path, monkeypatch, klass, medium):
    monkeypatch.setenv("KT_NO_DOTENV", "1")
    monkeypatch.setenv("KT_NO_WARMUP", "1")
    default_limiter.reset()
    app = create_app(load_settings({"DATA_DIR": str(ROOT / "data"), "LOG_DIR": str(tmp_path / "logs"),
                                    "DB_PATH": str(tmp_path / "state" / "app.db")}))
    client = sign_up(TestClient(app), klass=klass, medium=medium)
    for subject in SUBJECTS:
        body = client.get(f"/api/book/units?subject={subject}", headers=ORIGIN).json()
        assert body["class"] == klass and body["units"], subject
        assert all(s["available"] for s in body["subjects"])


@pytest.mark.skipif(not (ROOT / "data" / "exercises" / "c09-mat-en.json").exists(),
                    reason="maths exercises not built locally")
def test_exercises_route_takes_a_maths_exercise_label(tmp_path, monkeypatch):
    monkeypatch.setenv("KT_NO_DOTENV", "1")
    monkeypatch.setenv("KT_NO_WARMUP", "1")
    default_limiter.reset()
    app = create_app(load_settings({"DATA_DIR": str(ROOT / "data"), "LOG_DIR": str(tmp_path / "logs"),
                                    "DB_PATH": str(tmp_path / "state" / "app.db")}))
    client = sign_up(TestClient(app), klass=9, medium="english")
    body = client.get("/api/exercises?subject=maths&exercise=3.5&q=2", headers=ORIGIN).json()
    assert body["available"] and body["found"], body
    assert body["match"]["exercise"] == "3.5" and body["match"]["q_no"] == 2 and body["match"]["unit_no"] == 3
    assert client.get("/api/exercises?subject=maths&exercise=3.5;x", headers=ORIGIN).status_code == 422
    science = client.get("/api/exercises", headers=ORIGIN).json()  # the science listing is unchanged
    assert science["available"] and science["subject"] == "science"
