"""The core lesson (spec steps 1-7) end to end on structural fixtures with fakes."""

from app.progress.store import DAY

from .conftest import utter

YES = {"reply": "yes"}
NO = {"reply": "no"}


def test_full_lesson_topic_story_teach_score_gap_finish(rig):
    rig.llm.replies = {"aama": YES}
    rig.script(["placeholder request", "aama", None,
                "alphaword sonnen zebrine", "kwortle", "moplux"])
    result = rig.run()
    v = rig.voice
    said = v.said()
    # step 1: greeting with the name, then the printed page and topic confirmation
    assert said[0] == "greeting" and v.spoken[0][2] == {"name": "Student"}
    confirm = next(s for s in v.spoken if s[1] == "confirm_topic")
    assert confirm[2] == {"page": "10", "topic": "மாதிரி பாடம் c8-a"}
    # step 2: the story sentence by sentence, from the pack
    story = v.of("story")
    assert [e["index"] for e in story] == [0, 1, 2]
    assert [s[1] for s in v.spoken if s[0] == "speak"][:3] == [e["text"] for e in story]
    # step 3-4: flip, then teach mode during the teach turn
    assert said.index("flip") > said.index("confirm_topic")
    assert "teach" not in v.modes  # B3: the engine's 2 s fillers stay off while teaching
    # step 5: the filler right at the turn end, then the scores
    assert said[said.index("flip") + 1] == "thinking"
    scores = v.of("scores")[0]
    assert {i["idea_id"]: i["status"] for i in scores["ideas"]} == {
        "c8-a-i1": "covered", "c8-a-i2": "covered", "c8-a-i3": "missing", "c8-a-i4": "missing"}
    # step 6: praise quotes the transcript, then probes for the missing ideas
    praise = next(s for s in v.spoken if s[1] == "praise")
    assert praise[2]["idea"] == "alphaword sonnen"
    assert [e["idea_id"] for e in v.of("gap_idea")] == ["c8-a-i3", "c8-a-i4"]
    assert said.count("gap_right") == 2
    # step 7: the idea map turned greener, with the printed page
    imap = v.of("idea_map")[0]
    assert imap["page"] == 10
    assert all(i["status"] == "covered" for i in imap["ideas"])
    assert [i["first_status"] for i in imap["ideas"]] == ["covered", "covered", "missing", "missing"]
    assert said[-1] == "finish"
    assert v.of("done")[0]["saved"] is True and result.saved


def test_progress_store_gets_session_ideas_and_revisits(rig):
    rig.llm.replies = {"aama": YES}
    rig.script(["x", "aama", None, "alphaword", None, None, None, None, None, None, None, None, None])
    rig.run()
    p = rig.progress
    rows = p.conn.execute("SELECT idea_id, status, evidence FROM idea_results ORDER BY idea_id").fetchall()
    assert [r["idea_id"] for r in rows] == ["c8-a-i1", "c8-a-i2", "c8-a-i3", "c8-a-i4"]
    assert rows[0]["status"] == "covered" and rows[0]["evidence"] == "alphaword"
    rev = p.conn.execute("SELECT interval_days, due_at FROM revisits ORDER BY interval_days").fetchall()
    assert [r["interval_days"] for r in rev] == [3, 7, 21]
    started = p.conn.execute("SELECT started_at, ended_at, kind FROM lesson_sessions").fetchone()
    assert started["kind"] == "lesson" and started["ended_at"] is not None
    assert abs(rev[0]["due_at"] - started["started_at"] - 3 * DAY) < 60


def test_tapped_topic_card_skips_the_confirmation(rig):
    rig.script([None, "alphaword zebrine kwortle moplux"])
    rig.run({"topic_id": "c8-a"})
    assert "confirm_topic" not in rig.voice.said() and "greeting" not in rig.voice.said()
    assert rig.voice.listen_calls[0][:4] == ["alphaword", "zebrine", "kwortle", "moplux"]


def test_no_shows_three_cards_and_the_student_picks_by_voice(rig):
    rig.llm.replies = {"illa": NO, "rendaavathu": {"choice": 2}}
    rig.script(["x", "illa", "rendaavathu", None, "alphaword zebrine kwortle moplux"])
    result = rig.run()
    cards = rig.voice.of("topic_cards")[0]["cards"]
    assert len(cards) == 3
    assert result.topic_id == cards[1]["id"]
    assert "topic_pick" in rig.voice.said()


def test_tap_on_a_card_while_choosing(rig):
    rig.llm.replies = {"illa": NO}
    rig.script(["x", "illa", lambda: [(0.5, {"type": "control", "action": "pick", "topic_id": "c8-c"})],
                None, "alphaword zebrine kwortle moplux"])
    assert rig.run().topic_id == "c8-c"


def test_story_replays_on_repeat(rig):
    rig.llm.replies = {"innoru thadava sollu": {"command": "repeat", "answer": False}}
    rig.script(["innoru thadava sollu", None, "alphaword zebrine kwortle moplux"])
    rig.run({"topic_id": "c8-a"})
    assert len(rig.voice.of("story")) == 6  # told twice


def test_revisit_starts_at_the_flip(rig):
    sid = rig.progress.start_session(1, "c8-a", now=0)
    rig.progress.schedule_revisits(1, "c8-a", now=0)
    rid = rig.progress.due_revisits(1, now=10 * DAY)[0]["id"]
    del sid
    rig.script(["alphaword zebrine kwortle moplux"])
    rig.run({"revisit_id": rid})
    said = rig.voice.said()
    assert not rig.voice.of("story") and said[0] == "flip"
    done = rig.progress.conn.execute("SELECT done_at FROM revisits WHERE id = ?", (rid,)).fetchone()
    assert done["done_at"] is not None
    assert rig.progress.conn.execute(
        "SELECT kind FROM lesson_sessions ORDER BY id DESC").fetchone()["kind"] == "revisit"


def test_story_covers_some_ideas_and_new_ideas_say_not_told(library, progress, tmp_path):
    from app.book.store import BookStore
    from app.brain.content import Library

    from .conftest import Rig, standard_packs, write_library

    root = write_library(tmp_path / "d2", standard_packs(covers=["c8-a-i1", "c8-a-i2"]))
    lib = Library(BookStore(root), finder=lambda s, k: [])
    r = Rig(lib, progress)
    r.script([None, "alphaword", "kwortle", "zebrine", "moplux"])
    r.run({"topic_id": "c8-a"})
    assert r.voice.of("story_start")[0]["covers"] == ["c8-a-i1", "c8-a-i2"]
    kinds = {e["idea_id"]: e["told"] for e in r.voice.of("gap_kind")}
    assert kinds == {"c8-a-i2": True, "c8-a-i3": False, "c8-a-i4": False}
    # the "not told" line comes right before a new idea's probe, never before a told one
    sp = r.voice.spoken
    for i, s in enumerate(sp):
        if s[1] == "not_told":
            assert sp[i + 1][1].startswith("மாதிரி கேள்வி")
    assert r.voice.said().count("not_told") == 2


def test_praise_only_ideas_the_student_explained(rig):
    rig.script([None, "nothing useful", None, None, None, None, None, None, None, None, None])
    rig.run({"topic_id": "c8-a"})
    said = rig.voice.said()
    assert "nice_try" in said and "praise" not in said


def test_listen_events_tell_the_ui_the_turn_rules(rig):
    rig.script([None, "alphaword zebrine kwortle moplux"])
    rig.run({"topic_id": "c8-a"})
    teach = next(e for e in rig.voice.of("listen") if e["kind"] == "teach")
    assert teach["max_s"] == 240 and teach["end_silence_s"] is None


def test_utter_helper_shape():
    ev = utter("a b")
    assert ev[0][1]["event"] == "speech_start" and ev[-1][1]["type"] == "final"
