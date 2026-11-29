"""Book exercises parsed from the textbook PDFs (data/exercises, built offline by
scripts/extract_exercises.py) and the find_exercise lookup."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.book.exercises import EXERCISES_DIR, annotate_packs, find_exercise, kind_of
from app.config import ROOT

pytestmark = pytest.mark.skipif(not EXERCISES_DIR.exists(), reason="data/exercises not built")
SETTINGS = SimpleNamespace(data_dir=ROOT / "data")


def books():
    return [json.loads(f.read_text(encoding="utf-8")) for f in sorted(EXERCISES_DIR.glob("*.json"))]


def test_every_mcq_has_4_options_or_is_reported():
    for b in books():
        reported = {(p.get("unit_no"), p.get("part_no"), p.get("q_no")) for p in b["problems"]
                    if p["what"] == "mcq without 4 options"}
        for u in b["units"]:
            for part in u["parts"]:
                if part["kind"] != "mcq":
                    continue
                for q in part["questions"]:
                    if len(q["options"]) != 4:
                        assert (u["unit_no"], part["part_no"], q["q_no"]) in reported, (b["book_id"], q)


def test_question_numbers_are_consecutive_within_a_part_or_reported():
    for b in books():
        reported = {(p.get("unit_no"), p.get("part_no")) for p in b["problems"]
                    if p["what"] == "question numbers not consecutive"}
        for u in b["units"]:
            for part in u["parts"]:
                nos = [q["q_no"] for q in part["questions"]]
                if nos != list(range(1, len(nos) + 1)):
                    assert (u["unit_no"], part["part_no"]) in reported, (b["book_id"], u["unit_no"], nos)


def test_class_8_english_book_is_parsed_almost_completely():
    b = next(x for x in books() if x["book_id"] == "c08-sci-en")
    units = {u["unit_no"] for u in b["units"]}
    assert len(units) >= 20
    mcq = [q for u in b["units"] for p in u["parts"] if p["kind"] == "mcq" for q in p["questions"]]
    assert sum(len(q["options"]) == 4 for q in mcq) / len(mcq) >= 0.95
    first = next(u for u in b["units"] if u["unit_no"] == 1)["parts"][0]
    assert first["kind"] == "mcq" and first["part_no"] == 1
    q1 = first["questions"][0]
    assert q1["q_no"] == 1 and q1["options"] == ["CGS", "MKS", "FPS", "SI"] and q1["page"] == 9


def test_class_9_unit_12_is_covered_though_it_has_no_pack():
    b = next(x for x in books() if x["book_id"] == "c09-sci-en")
    u12 = next(u for u in b["units"] if u["unit_no"] == 12)
    assert u12["parts"] and u12["parts"][0]["questions"]


def test_find_exercise_by_numbers():
    res = find_exercise(SETTINGS, 8, "english", unit_no=1, part=1, q_no=1)
    assert res["found"] and res["match"]["options"] == ["CGS", "MKS", "FPS", "SI"]
    assert res["match"]["page"] == 9 and res["match"]["unit_no"] == 1
    by_kind = find_exercise(SETTINGS, 8, "english", unit_no=1, part="fill", q_no=2)
    assert by_kind["found"] and by_kind["match"]["kind"] == "fill"


def test_find_exercise_ambiguous_asks_one_clarifying_question():
    res = find_exercise(SETTINGS, 8, "english", part=1, q_no=2)
    assert not res["found"] and res["ambiguous"] and "unit" in res["clarify"].lower()
    assert len(res["candidates"]) >= 2


def test_find_exercise_missing_number_offers_the_nearest():
    res = find_exercise(SETTINGS, 8, "english", unit_no=1, part=1, q_no=40)
    assert not res["found"] and res["nearest"]
    assert res["nearest"][0]["unit_no"] == 1 and res["nearest"][0]["part_no"] == 1
    assert res["nearest"][0]["q_no"] == max(q["q_no"] for q in [n for n in res["nearest"]])


def test_packs_carry_the_printed_numbering_and_rerun_changes_nothing():
    pack = json.loads((ROOT / "data" / "packs" / "c8-1.2.json").read_text(encoding="utf-8"))
    q = next(x for x in pack["exercise_questions"] if x["id"] == "c8-1-q01")
    assert (q["unit_no"], q["part_no"], q["q_no"]) == (1, 1, 1) and len(q["options"]) == 4
    assert annotate_packs(write=False)["changed_packs"] == 0


def test_part_kinds():
    assert kind_of("Choose the best answer.") == "mcq"
    assert kind_of("Fill in the blanks.") == "fill"
    assert kind_of("Match the following.") == "match"
    assert kind_of("Answer briefly.") == "answer"
