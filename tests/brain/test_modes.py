"""Situations C, D, F, G, H on structural fixtures with fakes."""

from types import SimpleNamespace


# ---- C: homework doubt ---------------------------------------------------------------------
def test_doubt_grounded_answer_then_one_line_teach_back(rig):
    rig.lesson.doubt_answer = lambda q: {"answer": "மாதிரி பதில் (பக்கம் 10).", "in_book": True,
                                         "grounded": True, "pages": [10],
                                         "nearest_topic": {"id": "c8-a", "page": 10}}
    rig.script(["alphaword sonnen"])
    result = rig.run_mode({"mode": "doubt", "question": "placeholder doubt"})
    v = rig.voice
    ans = v.of("doubt_answer")[0]
    assert ans["pages"] == [10] and ans["in_book"] is True
    assert "doubt_teachback" in v.said()
    scores = v.of("scores")[0]
    assert scores["ideas"][0]["status"] == "covered"
    assert next(s for s in v.spoken if s[1] == "praise")[2]["idea"] == "alphaword sonnen"
    rows = rig.progress.conn.execute("SELECT idea_id FROM idea_results").fetchall()
    assert [r["idea_id"] for r in rows] == ["c8-a-i1"]  # only what was said is recorded
    assert v.of("done")[0]["mode"] == "doubt" and result.saved


def test_doubt_not_in_the_book_is_honest_and_stops(rig):
    rig.lesson.doubt_answer = lambda q: {"answer": "இது உங்க புத்தகத்துல இல்ல.", "in_book": False,
                                         "grounded": False}
    rig.script([])
    rig.run_mode({"mode": "doubt", "question": "placeholder"})
    assert rig.voice.of("doubt_answer")[0]["in_book"] is False
    assert "doubt_teachback" not in rig.voice.said()


def test_doubt_uses_the_ladder_when_installed(rig):
    calls = []

    class L:
        level = 0

        def start(self, question=None, *, idea=None):
            calls.append(question)
            self.level = 1
            return SimpleNamespace(level=1, level_name="book", sentences=["[book s1]"], steps=[],
                                   citations=[SimpleNamespace(page=11, chunk_id="c", topic_id="c8-a")],
                                   check_question=None, honest_refusal=False, refusal=None,
                                   nearest_topic=None, verified=True)

    rig.lesson.ladder_factory = lambda p: L()
    rig.script(["alphaword"])
    rig.run_mode({"mode": "doubt", "question": "placeholder doubt"})
    assert calls == ["placeholder doubt"]
    assert rig.voice.of("explain")[0]["pages"] == [11]
    assert "doubt_teachback" in rig.voice.said()


# ---- D: book exercise ----------------------------------------------------------------------
def test_exercise_hints_then_full_answer_after_two_tries(rig):
    rig.script(["something", "something else"])
    rig.run_mode({"mode": "exercise", "topic_id": "c8-a", "exercise_id": "c8-a-q1"})
    v = rig.voice
    assert v.of("exercise")[0]["page"] == 12
    assert [h["index"] for h in v.of("hint")] == [1, 2]
    assert v.of("exercise_answer")[0]["text"] == "placeholder full answer"
    assert v.said().index("exercise_answer") > v.said().index("exercise_hint")


def test_exercise_full_answer_on_request(rig):
    rig.llm.replies = {"answer-a sollu": {"wants_answer": True, "answer": False}}
    rig.script(["answer-a sollu"])
    rig.run_mode({"mode": "exercise", "topic_id": "c8-a"})
    assert len(rig.voice.of("hint")) == 1 and rig.voice.of("exercise_answer")


def test_exercise_right_answer_needs_no_full_answer(rig):
    rig.script(["alphaword zebrine"])
    rig.run_mode({"mode": "exercise", "topic_id": "c8-a"})
    assert not rig.voice.of("exercise_answer") and "gap_right" in rig.voice.said()


# ---- F: exam-eve revision ------------------------------------------------------------------
def test_revision_goes_weakest_first_over_the_chapter(rig):
    p = rig.progress
    sid = p.start_session(1, "c8-b")
    p.record_idea(sid, "c8-b-i2", "missing")   # weakest
    p.record_idea(sid, "c8-b-i1", "covered")
    p.record_idea(sid, "c8-b-i1", "covered")
    rig.script(["zebrine"] + [None] * 10)
    rig.run_mode({"mode": "revision", "topic_id": "c8-a"})
    items = [e["idea_id"] for e in rig.voice.of("revision_item")]
    assert items[0] == "c8-b-i2" and items[1] == "c8-b-i1"
    assert len(items) == 8  # capped
    assert rig.voice.said()[-1] == "revision_done"
    kinds = {r["kind"] for r in p.conn.execute("SELECT kind FROM lesson_sessions WHERE id > ?", (sid,))}
    assert kinds == {"revision"}


# ---- G: English medium term cards ----------------------------------------------------------
def test_english_medium_gets_term_cards(rig):
    rig.voice.profile["medium"] = "english"
    rig.script([None, "alphaword zebrine kwortle moplux"])
    rig.run({"topic_id": "c8-a"})
    cards = rig.voice.of("term_cards")[0]["terms"]
    assert cards[0] == {"en": "alphaword", "ta": "மாதிரி சொல்"}
    assert "terms_card" in rig.voice.said()


def test_tamil_medium_gets_no_term_cards(rig):
    rig.script([None, "alphaword zebrine kwortle moplux"])
    rig.run({"topic_id": "c8-a"})
    assert not rig.voice.of("term_cards")


# ---- H: exam answer ------------------------------------------------------------------------
def test_exam_answer_is_a_text_event_in_the_students_medium(rig):
    rig.script(["alphaword sonnen zebrine"])
    rig.run_mode({"mode": "exam_answer", "topic_id": "c8-a", "marks": 5})
    ev = rig.voice.of("exam_answer")[0]
    assert ev["marks"] == 5 and ev["medium"] == "tamil" and ev["text"]
    assert ev["text"] not in [s[1] for s in rig.voice.spoken]  # to read, not spoken
    assert "5-mark" in rig.llm.last_exam and "alphaword sonnen zebrine" in rig.llm.last_exam
    assert "exam_answer_ready" in rig.voice.said()
