"""Answer keys are built from the book with three independent votes and a quote that is really in
the unit text; anything less is "key_unsure". A fake model stands in for the real one."""

import json

from app.practice import keys

UNIT = [{"printed_page": 2, "text": "The FPS system is the British system of units based on foot, pound and second."},
        {"printed_page": 3, "text": "The unit of solid angle is steradian."}]
TEXT = "\n".join(f"[page {c['printed_page']}] {c['text']}" for c in UNIT)
QUESTIONS = [{"id": "1-1-1", "text": "Which system is British?", "options": ["CGS", "MKS", "FPS", "SI"]},
             {"id": "1-1-2", "text": "Solid angle unit?", "options": ["radian", "steradian", "degree", "pascal"]}]
QUOTES = {"1-1-1": ("FPS", "The FPS system is the British system of units"),
          "1-1-2": ("steradian", "The unit of solid angle is steradian")}


def honest(messages):
    """Answers from the shown (shuffled) options, so the mapping back is really exercised."""
    body = messages[1]["content"]
    rows = []
    for q in QUESTIONS:
        block = body.split(f"id: {q['id']}")[1].split("id: 1-1-")[0]
        letter = next(line[1] for line in block.splitlines() if line.startswith("(") and QUOTES[q["id"]][0] in line)
        rows.append({"id": q["id"], "answer": letter, "quote": QUOTES[q["id"]][1]})
    return {"answers": rows}


def test_three_agreeing_votes_with_a_real_quote_make_a_key_even_with_shuffled_options():
    got = keys.build_unit(TEXT, UNIT, QUESTIONS, ask=honest)
    assert got["1-1-1"]["status"] == "key_book" and got["1-1-1"]["key"] == "c" and got["1-1-1"]["page"] == 2
    assert got["1-1-2"]["key"] == "b" and got["1-1-2"]["page"] == 3 and len(got["1-1-2"]["votes"]) == 3


def test_one_dissenting_vote_leaves_the_question_unsure():
    calls = iter(range(100))

    def wobbly(messages):
        reply = honest(messages)
        if next(calls) == 1:  # the second vote picks a wrong option letter for the first question
            reply["answers"][0]["answer"] = "d" if reply["answers"][0]["answer"] != "d" else "a"
        return reply
    got = keys.build_unit(TEXT, UNIT, QUESTIONS, ask=wobbly)
    assert got["1-1-1"]["status"] == "key_unsure" and got["1-1-1"]["key"] == ""
    assert got["1-1-2"]["status"] == "key_book"


def test_agreement_without_a_real_quote_is_a_key_by_the_votes_and_never_an_invented_quote():
    def invented(messages):
        reply = honest(messages)
        for row in reply["answers"]:
            row["quote"] = "The metre was invented in 1990 by the British."
        return reply
    got = keys.build_unit(TEXT, UNIT, QUESTIONS, ask=invented)
    assert {v["status"] for v in got.values()} == {"key_votes"} and all(v["page"] is None for v in got.values())
    assert all(v["quote"] == "" and v["key"] for v in got.values())


def test_a_failed_or_broken_vote_means_unsure_not_a_guess():
    assert {v["status"] for v in keys.build_unit(TEXT, UNIT, QUESTIONS, ask=lambda m: None).values()} == {"key_unsure"}
    assert {v["status"] for v in keys.build_unit(TEXT, UNIT, QUESTIONS, ask=lambda m: {"answers": "x"}).values()} \
        == {"key_unsure"}


def test_keys_and_a_review_sheet_are_written_next_to_the_exercises(tmp_path):
    book = {"book_id": "c08-sci-en", "units": [{"unit_no": 1, "parts": [{"part_no": 1, "kind": "mcq", "title": "t",
            "options": [], "questions": [{"q_no": 1, "text": QUESTIONS[0]["text"], "options": QUESTIONS[0]["options"],
                                          "page": 2}]}]}]}
    keys.save(tmp_path, book, {"1-1-1": {"key": "c", "quote": "q", "page": 2, "votes": ["c", "c", "c"],
                                        "status": "keyed"}})
    assert keys.lookup(tmp_path, "c08-sci-en", 1, 1, 1)["key"] == "c" and keys.lookup(tmp_path, "c08-sci-en", 1, 1, 9) is None
    sheet = (tmp_path / "keys" / "c08-sci-en.csv").read_text(encoding="utf-8-sig")
    assert "keyed" in sheet and "(c) FPS" in sheet
    assert json.loads((tmp_path / "keys" / "c08-sci-en.json").read_text(encoding="utf-8"))["1-1-1"]["key"] == "c"


def test_old_agreeing_entries_without_a_quote_are_upgraded_on_load(tmp_path):
    (tmp_path / "keys").mkdir()
    (tmp_path / "keys" / "b.json").write_text(json.dumps({
        "1-1-1": {"key": "", "quote": "", "page": None, "votes": ["a", "a", "a"], "status": "key_unsure"},
        "1-1-2": {"key": "", "quote": "", "page": None, "votes": ["a", "d", "a"], "status": "key_unsure"},
        "1-1-3": {"key": "", "quote": "", "page": None, "votes": ["a", "a"], "status": "key_unsure"}}), encoding="utf-8")
    got = keys.load(tmp_path, "b")
    assert got["1-1-1"]["status"] == "key_votes" and got["1-1-1"]["key"] == "a"
    assert got["1-1-2"]["status"] == "key_unsure" and got["1-1-3"]["status"] == "key_unsure"
