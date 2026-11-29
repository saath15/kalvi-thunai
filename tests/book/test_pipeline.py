"""Offline unit tests for the book pipeline, on a few real extracted pages (tests/book/fixtures)."""

import json
from pathlib import Path

import pytest

from app.book.build import build_lexicon
from app.book.chunk import MAX_TOKENS, chunk_section, n_tokens
from app.book.extract import fix_tamil, tamil_garble
from app.book.packs import IDEA_MIN, evidence_score, pick_sentence, validate_ideas, validate_story
from app.book.structure import build_structure, heading_style
from app.book.translit import phonetic_key, tamil_ratio, to_latin

FIX = Path(__file__).parent / "fixtures"


def _pages(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def c8():
    d = _pages("c08_pages.json")
    return build_structure({"pages": d["pages"]}, klass=8, term=None, medium="en", book_id="c08-sci-en")


def test_heading_style_is_learned_from_numbered_headings():
    d = _pages("c08_pages.json")
    font, size = heading_style(d["pages"])
    assert font == "Verdana-Bold" and size == 12.0
    d6 = _pages("c06_pages.json")
    assert heading_style(d6["pages"])[1] == 14.0


def test_class8_unit_opener_and_sections(c8):
    unit = c8["units"][0]
    assert unit["no"] == 1 and unit["title"] == "Measurement"
    ids = [s["id"] for s in unit["sections"]]
    assert ids[:3] == ["c8-1.0", "c8-1.1", "c8-1.2"]
    sec12 = unit["sections"][2]
    assert sec12["title"] == "International System of Units"  # wrapped heading joined
    assert sec12["printed_page"] == 2
    assert any(b["type"] == "table" for b in sec12["blocks"])


def test_class8_exercises_are_the_books_own(c8):
    qs = c8["exercises"]
    assert qs, "exercise questions parsed"
    first = qs[0]
    assert first["part"].startswith("Choose the best answer")
    assert "British System" in first["text"]
    assert first["options"][:2] == ["a) CGS", "b) MKS"]


def test_class8_bilingual_glossary_pairs(c8):
    pairs = {g["en"]: g["ta"] for g in c8["glossary"]}
    assert pairs.get("Acid") == "அமிலம்"
    assert pairs.get("Acid rain") == "அமிலமழை"
    assert all(tamil_ratio(g["ta"]) > 0.9 for g in c8["glossary"])


def test_class6_glossary_row_layout():
    d = _pages("c06_pages.json")
    s = build_structure({"pages": d["pages"]}, klass=6, term=1, medium="en", book_id="c06-sci-en-t1")
    pairs = {g["en"]: g["ta"] for g in s["glossary"]}
    assert pairs["Abacus"] == "மணிச் சட்டம்"
    assert pairs["Calculator"] == "கணிப்பான், கணக்கிடும் கருவி"
    assert pairs["Programmer"] == "நிரலர்"


def test_chunks_respect_section_bounds(c8):
    for sec in c8["units"][0]["sections"]:
        for c in chunk_section(sec, klass=8, subject="science", medium="en"):
            assert c["section_id"] == sec["id"]
            assert c["tokens"] <= MAX_TOKENS
            assert c["printed_page"] >= 1


def test_tamil_repairs_are_deterministic():
    assert fix_tamil("தமிழ்்நநாடு") == "தமிழ்நாடு"
    assert fix_tamil("எட்்டடாாம்") == "எட்டாம்"
    assert fix_tamil("தEோற்றப்பிழை") == "தோற்றப்பிழை"
    assert fix_tamil("நந்தினி") == "நந்தினி"  # real doubled consonant with pulli stays
    assert tamil_garble("ப�ோன்") > 0


def test_transliteration_and_phonetic_key_match_tanglish():
    assert to_latin("இலை") == "ilai"
    assert phonetic_key("elai") == phonetic_key("இலை")
    assert phonetic_key("thanni") == phonetic_key("தண்ணி")


def test_lexicon_from_real_glossary_words():
    gl = [{"en": "Linear motion", "ta": "நேர்கோட்டு இயக்கம்"},
          {"en": "Rotatory motion", "ta": "சுழற்சி இயக்கம்"},
          {"en": "Nodes", "ta": "இலைக் கணு"}]
    lex = build_lexicon(gl, [])
    words = {e["ta"]: e["en"] for e in lex if not e["phrase"]}
    assert words.get("இயக்கம்") == "motion"
    assert "இலை" not in words  # one phrase only: never map leaf to "Nodes"


CHUNK = {"id": "en-c8-1.2-01", "section_id": "c8-1.2", "printed_page": 2,
         "text": "Scientists chose seven physical quantities as Base Quantities and defined a Standard "
                 "Unit to measure each one. They are known as Base Units or Fundamental Units."}


def _idea(en, cid="en-c8-1.2-01"):
    return {"en": en, "ta": "ஏழு அடிப்படை அளவுகள் உள்ளன.", "probe_ta": "எத்தனை அடிப்படை அளவுகள்?",
            "terms": ["base quantity"], "chunk_id": cid}


def test_code_picks_a_verbatim_sentence_as_evidence():
    raw = {"key_ideas": [_idea("Scientists picked seven base quantities, each with a standard unit.")]}
    clean, dropped = validate_ideas(raw, {CHUNK["id"]: CHUNK}, "c8-1.2", set())
    idea = clean["key_ideas"][0]
    assert idea["evidence"] in CHUNK["text"]  # exact substring by construction
    assert idea["evidence"].startswith("Scientists chose seven")
    assert idea["evidence_score"] >= IDEA_MIN and idea["page"] == 2


def test_an_idea_with_no_matching_sentence_is_dropped():
    raw = {"key_ideas": [_idea("Light travels fastest in a vacuum and slows down in glass.")]}
    clean, dropped = validate_ideas(raw, {CHUNK["id"]: CHUNK}, "c8-1.2", set())
    assert clean["key_ideas"] == []
    assert dropped and f"< {IDEA_MIN}" in dropped[0]["reason"]
    _, score = pick_sentence(CHUNK["text"], "Light travels fastest in a vacuum and slows down in glass.")
    assert score < IDEA_MIN


def test_every_committed_quote_is_an_exact_substring_of_a_book_sentence():
    """Committed packs: each quote is a single sentence (or 30-word window) of its chunk.
    The chunk text itself is local only, so this runs where data/index exists."""
    data = Path(__file__).resolve().parents[2] / "data"
    if not (data / "index" / "chunks.json").exists() or not any((data / "packs").glob("c*.json")):
        pytest.skip("needs the local full index and built packs")
    chunks = {c["id"]: c for c in json.loads((data / "index" / "chunks.json").read_text(encoding="utf-8"))}
    n = 0
    for f in (data / "packs").glob("c*.json"):
        p = json.loads(f.read_text(encoding="utf-8"))
        if p["provenance"].get("prompt_version", 0) < 4:
            continue
        for i in p["key_ideas"]:
            if i["chunk_id"] not in chunks:
                continue  # this book is not ingested on this machine (the text is never committed)
            assert i["evidence"] in chunks[i["chunk_id"]]["text"], (p["id"], i["id"])
            assert i["evidence_score"] >= IDEA_MIN
            n += 1
    assert n > 0


def _story(words, covers, tag=None):
    return {"setting": "kitchen", "covers": covers,
            "sentences": [{"ta": " ".join(["சொல்"] * words), "idea_ids": tag if tag is not None else covers}]}


def test_story_rule_60_to_110_words_covering_3_or_4_ideas():
    ids = ["a", "b", "c", "d", "e"]
    ok, drop = validate_story(_story(80, ["a", "b", "c"]), ids)
    assert ok and ok["approved"] is False and ok["audio"] is None and ok["covers"] == ["a", "b", "c"]
    assert validate_story(_story(45, ["a", "b", "c"]), ids)[0] is None       # too short
    assert validate_story(_story(130, ["a", "b", "c"]), ids)[0] is None      # too long
    assert validate_story(_story(80, ["a", "b"]), ids)[0] is None            # covers too few
    assert validate_story(_story(80, ["a", "b", "c", "d", "e"]), ids)[0] is None  # too many
    assert validate_story(_story(80, ["a", "b", "x"]), ids)[0] is None       # unknown id dropped -> 2
    _, drop = validate_story(_story(80, ["a", "b", "c"], tag=["a"]), ids)
    assert "no sentence explains" in drop["reason"]