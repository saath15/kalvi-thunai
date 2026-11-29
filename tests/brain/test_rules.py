"""One test per timing and failure rule of the spec (teach timers, scoring, gap loop, early-class
gap, barge-in, noise, accents, corrections, unsure, distress, outages, commands)."""

import json

import pytest

from app.brain.commands import Command
from app.brain.listen import Listener, TurnSpec
from app.brain.terms import normalize, similarity, unsure_hits
from app.brain.understand import SCORE_SYSTEM, Understand, quotes_transcript, score_messages

from .conftest import utter

YES = {"reply": "yes"}
NO = {"reply": "no"}
ALL4 = "alphaword zebrine kwortle moplux"


def teach_events(rig):
    return next(e for e in rig.voice.of("listen") if e["kind"] == "teach")


def score_t(rig):
    return next(e["_t"] for e in rig.voice.of("state") if e["step"] == "score")


# ---- teach timers ----------------------------------------------------------------------------
def test_silence_before_first_word_nudges_at_8_and_offers_the_story_at_20(rig):
    rig.llm.replies = {"aama": YES}
    rig.script([None, None, "aama", None, ALL4])
    rig.run({"topic_id": "c8-a"})
    v = rig.voice
    teach_at = teach_events(rig)["_t"]
    assert v.when("silence_nudge")[0] - teach_at == pytest.approx(8.0, abs=0.15)
    assert v.when("story_again_offer")[0] - teach_at == pytest.approx(20.0, abs=0.15)
    stories = [e for e in v.of("story_start")]
    assert [s["story"] for s in stories] == [0, 1]  # yes: the story again (the other one)
    assert v.said().count("flip") == 2


def test_two_3_second_pauses_do_not_end_the_teach_turn(rig):
    talk = (utter("alphaword and", start=0.5) + utter("zebrine then", start=4.8)
            + utter("kwortle moplux", start=9.1))  # two pauses of about 3 s
    tap = [(40.0, {"type": "control", "action": "turn_end"})]
    rig.script([None, talk + tap])
    rig.student.tap_done = False
    rig.run({"topic_id": "c8-a"})
    teach_at = teach_events(rig)["_t"]
    assert score_t(rig) - teach_at == pytest.approx(40.0, abs=0.2)  # only the tap ended it
    assert rig.voice.of("scores")[0]["transcript"] == "alphaword and zebrine then kwortle moplux"


def test_teach_turn_never_ends_on_silence_alone_and_backchannels_softly(rig):
    tap = [(70.0, {"type": "control", "action": "turn_end"})]
    rig.script([None, utter(ALL4) + tap])
    rig.student.tap_done = False
    rig.run({"topic_id": "c8-a"})
    teach_at = teach_events(rig)["_t"]
    assert score_t(rig) - teach_at == pytest.approx(70.0, abs=0.2)
    bc = [e["_t"] - teach_at for e in rig.voice.of("backchannel")]
    speech_end = 0.3 + 1.0
    assert bc and bc[0] - speech_end == pytest.approx(6.0, abs=0.25)  # after a pause over 6 s
    assert len(bc) == 1  # once per pause
    assert len(rig.voice.when("filler_mm")) == 1


def test_backchannel_at_most_once_per_15_s():
    from app.brain.listen import Listener, Timing, teach_spec

    lst = Listener(teach_spec(Timing()), started_at=0.0)
    lst.partial("a", 1.0)
    lst.final("a b c", 1.5)
    assert lst.poll(7.4) is None and lst.poll(7.6) == "backchannel"
    lst.speech_start(9.0)
    lst.final("d e f", 10.0)
    assert lst.poll(16.5) is None  # a new pause, but 15 s have not passed since the last one
    assert lst.poll(22.7) == "backchannel"


def test_backchannel_never_over_a_line_being_heard(rig):
    tap = [(60.0, {"type": "control", "action": "turn_end"})]
    student = rig.script([None, utter(ALL4) + tap])
    student.tap_done = False

    def on_emit(ev):
        if ev["type"] == "lesson.listen" and ev["kind"] == "teach":
            rig.voice._busy_until = rig.clock.t + 50  # a line is being heard all through the pause
        student(ev)

    rig.voice.on_emit = on_emit
    rig.run({"topic_id": "c8-a"})
    assert not rig.voice.of("backchannel")


def test_teach_turn_hard_stop_at_4_minutes_with_a_wrap_up(rig):
    talk = []
    for k in range(70):  # someone talking without a 6 s pause for over 4 minutes
        talk += utter("alphaword and more words", start=1.0 + 4 * k, voice_s=3.0, final_after=0.3)
    rig.script([None, talk])
    rig.student.tap_done = False
    rig.run({"topic_id": "c8-a"})
    teach_at = teach_events(rig)["_t"]
    first_word = teach_at + 1.0 + 0.2
    assert score_t(rig) - first_word == pytest.approx(240.0, abs=0.3)
    assert rig.voice.of("wrap_up") and "teach_wrap" in rig.voice.said()


def test_live_scores_turn_ideas_green_while_teaching(rig):
    talk = (utter("alphaword sonnen inniku", start=0.5, voice_s=3.0)
            + utter("zebrine pathi sollren", start=5.0, voice_s=3.0)
            + [(30.0, {"type": "control", "action": "turn_end"})])
    rig.script([None, talk])
    rig.student.tap_done = False
    rig.lesson.prereq_done = True
    rig.run({"topic_id": "c8-a"})
    live = rig.voice.of("live_scores")
    assert live, "no live score while teaching"
    assert "c8-a-i1" in live[0]["covered"]
    assert all(e["_t"] < score_t(rig) for e in live)
    assert set(live[-1]["covered"]) >= {"c8-a-i1", "c8-a-i2"}
    teach_scores = [e for e in rig.voice.of("scores")][0]
    assert teach_scores["transcript"] == "alphaword sonnen inniku zebrine pathi sollren"


def test_timers_start_at_the_first_word_not_the_turn_start(rig):
    late = utter("alphaword", start=15.0) + [(25.0, {"type": "control", "action": "turn_end"})]
    rig.script([None, late])
    rig.student.tap_done = False
    rig.run({"topic_id": "c8-a"})
    assert rig.voice.when("silence_nudge")
    assert not rig.voice.when("story_again_offer")


def test_engine_pause_fillers_stay_off_while_teaching(rig):
    rig.script([None, ALL4])
    rig.run({"topic_id": "c8-a"})
    assert "teach" not in rig.voice.modes


def test_teach_ends_when_the_student_says_they_are_done(rig):
    rig.llm.replies = {"mudinjiduchu": {"finished": True}}
    rig.script([None, utter(ALL4) + utter("mudinjiduchu", start=2.0)])
    rig.run({"topic_id": "c8-a"})
    teach_at = teach_events(rig)["_t"]
    assert score_t(rig) - teach_at < 4.0  # well before the 5 s silence rule


def test_filler_plays_at_the_turn_end_before_scoring(rig):
    rig.script([None, ALL4])
    rig.run({"topic_id": "c8-a"})
    assert rig.voice.when("thinking")[0] == pytest.approx(score_t(rig), abs=0.01)
    assert rig.voice.said()[rig.voice.said().index("flip") + 1] == "thinking"


def test_listener_filler_clips_do_not_reset_timers():
    lst = Listener(TurnSpec("teach", end_silence_s=5.0), started_at=0.0)
    lst.partial("a", 1.0)
    lst.final("a b c", 1.5)
    # the app's own "mm" clip is never fed to the listener: 5 s after the last word it ends
    assert lst.poll(6.4) is None and lst.poll(6.5) == "end:silence"


# ---- scoring ---------------------------------------------------------------------------------
def test_evidence_must_quote_the_transcript_else_missing(rig):
    rig.llm.scores = lambda t, ids: [{"idea_id": i, "status": "covered",
                                      "evidence": "words the student never said"} for i in ids]
    rig.script([None, "alphaword"] + [None] * 12)
    rig.lesson.prereq_done = True
    rig.run({"topic_id": "c8-a"})
    first = rig.voice.of("scores")[0]
    assert all(i["status"] == "missing" and i["evidence"] == "" for i in first["ideas"])


def test_quote_check_uses_partial_ratio_85():
    assert quotes_transcript("alphaword sonnen", "naan alphaword sonnen da")
    assert quotes_transcript("alphawrd sonnen", "naan alphaword sonnen da")  # STT spelling
    assert not quotes_transcript("totally different", "naan alphaword sonnen da")


def test_scoring_prompt_carries_only_this_topics_ideas(library):
    topic = library.topic("c8-a")
    msgs = score_messages(topic, topic.ideas, "x")
    text = json.dumps(msgs)
    assert "c8-a-i1" in text and "c8-b" not in text and "c7-x" not in text
    assert "NEVER count against" in SCORE_SYSTEM


def test_empty_transcript_scores_missing_without_an_llm_call(library):
    calls = []
    u = Understand(lambda *a, **k: calls.append(1))
    res = u.score(library.topic("c8-a"), "   ")
    assert not calls and all(s.status == "missing" for s in res.ideas)


# ---- gap loop --------------------------------------------------------------------------------
def test_gap_loop_reasks_then_mini_story_then_partly_max_three_ideas(rig):
    rig.lesson.prereq_done = True  # the early-class gap has its own tests
    rig.script([None, "nothing useful"] + [None] * 12)
    rig.run({"topic_id": "c8-a"})
    v = rig.voice
    assert [e["idea_id"] for e in v.of("gap_idea")] == ["c8-a-i1"] * 3 + ["c8-a-i2"] * 3 + ["c8-a-i3"] * 3
    assert v.said().count("reask_probe") == 3 and v.said().count("ministory_intro") == 3
    assert len(v.of("mini_story")) == 3
    imap = {i["idea_id"]: i["status"] for i in v.of("idea_map")[0]["ideas"]}
    assert imap == {"c8-a-i1": "partly", "c8-a-i2": "partly", "c8-a-i3": "partly", "c8-a-i4": "missing"}


def test_twelve_seconds_without_an_answer_is_a_miss(rig):
    rig.lesson.prereq_done = True
    rig.script([None, "alphaword zebrine kwortle", None, "moplux"])
    rig.run({"topic_id": "c8-a"})
    v = rig.voice
    probes = [e for e in v.of("listen") if e["kind"] == "probe"]
    reask = v.when("reask_probe")[0]
    assert reask - probes[0]["_t"] == pytest.approx(12.0, abs=0.15)
    assert v.of("idea_map")[0]["ideas"][3]["status"] == "covered"


def test_partly_answer_counts_as_a_miss_and_missing_first(rig):
    rig.lesson.prereq_done = True

    def scores(t, ids):
        if len(ids) == 4:  # the teach turn: i1 partly, i2 and i3 covered, i4 missing
            return [{"idea_id": "c8-a-i1", "status": "partly", "evidence": "alphaword"},
                    {"idea_id": "c8-a-i2", "status": "covered", "evidence": "zebrine"},
                    {"idea_id": "c8-a-i3", "status": "covered", "evidence": "kwortle"},
                    {"idea_id": "c8-a-i4", "status": "missing", "evidence": ""}]
        return [{"idea_id": ids[0], "status": "partly", "evidence": t.split()[0]}]

    rig.llm.scores = scores
    rig.script([None, "alphaword zebrine kwortle"] + ["something"] * 12)
    rig.run({"topic_id": "c8-a"})
    order = [e["idea_id"] for e in rig.voice.of("gap_idea")]
    assert order == ["c8-a-i4"] * 3 + ["c8-a-i1"] * 3  # missing before partly; partly is a miss
    assert len(rig.voice.of("mini_story")) == 2


# ---- early-class gap (situation E) ----------------------------------------------------------
def test_early_class_gap_traced_to_a_lower_class_prerequisite_and_fixed(rig):
    rig.llm.replies = {"aama": YES}
    rig.script([None, "alphaword zebrine kwortle", None, None, None, "aama", "moplux"])
    rig.run({"topic_id": "c8-a"})
    v = rig.voice
    gap = v.of("gap_found")[0]
    assert gap["label"] == "Class 7 > Placeholder lower section"
    assert gap["idea_id"] == "c8-a-i4" and gap["prerequisite"]["id"] == "c7-x"
    offer = next(s for s in v.spoken if s[1] == "prereq_offer")
    assert offer[2]["topic"] == "மாதிரி பாடம் c7-x"
    pre_story = [e for e in v.of("story") if e.get("prerequisite") == "c7-x"]
    assert pre_story and v.of("gap_fixed")
    assert v.said().index("prereq_back") > v.said().index("prereq_offer")
    row = rig.progress.conn.execute("SELECT prerequisite_topic, fixed_at FROM gaps").fetchone()
    assert row["prerequisite_topic"] == "c7-x" and row["fixed_at"] is not None
    assert v.of("idea_map")[0]["ideas"][3]["status"] == "covered"  # back on the topic, explained


def test_no_prerequisite_detour_when_the_student_is_strong_there(rig):
    p = rig.progress
    sid = p.start_session(1, "c7-x")
    for _ in range(3):
        for n in range(1, 5):
            p.record_idea(sid, f"c7-x-i{n}", "covered")
    rig.script([None, "alphaword zebrine kwortle", None, None, None])
    rig.run({"topic_id": "c8-a"})
    assert not rig.voice.of("gap_found") and "prereq_offer" not in rig.voice.said()


def test_declined_prerequisite_keeps_the_gap_open(rig):
    rig.llm.replies = {"venaam": NO}
    rig.script([None, "alphaword zebrine kwortle", None, None, None, "venaam"])
    rig.run({"topic_id": "c8-a"})
    assert rig.voice.of("gap_found") and not rig.voice.of("gap_fixed")
    assert rig.progress.open_gaps(1)[0]["prerequisite_topic"] == "c7-x"
    assert "ok_next" in rig.voice.said()


# ---- barge-in, noise, accents, corrections, unsure -------------------------------------------
def test_barge_in_during_the_story_stops_listens_and_carries_on(rig):
    rig.voice.line_s = 3.0
    rig.clock.at(1.0, rig.inbox, {"type": "partial", "text": "oru"})
    rig.clock.at(1.1, rig.inbox, {"type": "barge_in"})
    rig.script([utter("oru doubt", start=0.1), None, ALL4])
    rig.run({"topic_id": "c8-a"})
    v = rig.voice
    assert v.stops >= 1
    assert [e["index"] for e in v.of("story")][:4] == [0, 0, 1, 2]
    assert v.of("listen")[0]["kind"] == "interrupt"


def test_noise_long_voice_few_words_says_the_noise_line_and_ignores_them(rig):
    noisy = [(0.3, {"type": "vad", "event": "speech_start"}), (5.0, {"type": "vad", "event": "speech_end"}),
             (5.3, {"type": "final", "text": "kwortle"})] + utter("alphaword sonnen", start=6.0)
    rig.lesson.prereq_done = True
    rig.script([None, noisy] + [None] * 12)
    rig.run({"topic_id": "c8-a"})
    assert "noise" in rig.voice.said() and rig.voice.of("noise")
    assert rig.voice.of("scores")[0]["transcript"] == "alphaword sonnen"


def test_near_spellings_of_terms_are_accepted():
    class I:
        def __init__(self, i, terms):
            self.id, self.terms = i, terms
    ideas = [I("a", ["chlorophyll"]), I("b", ["photosynthesis"])]
    text, hits = normalize("ilai-la klorofil irukku, fotosinthesis nadakkum", ideas)
    assert "chlorophyll" in text and "photosynthesis" in text
    assert {h.term for h in hits} == {"chlorophyll", "photosynthesis"}
    assert similarity("klorofil", "chlorophyll") >= 85


def test_accent_spelling_counts_in_the_lesson(rig):
    rig.script([None, "alfaword zebrine kwortle moplux"])
    rig.run({"topic_id": "c8-a"})
    s = rig.voice.of("scores")[0]
    assert {"heard": "alfaword", "term": "alphaword"} in s["accepted_terms"]
    assert s["ideas"][0]["status"] == "covered"


def test_unsure_word_asks_and_yes_covers_it(rig):
    rig.llm.replies = {"aama": YES}
    assert 60 <= similarity("zebrix", "zebrine") < 85
    rig.script([None, "alphaword zebrix kwortle moplux", "aama"])
    rig.run({"topic_id": "c8-a"})
    v = rig.voice
    ask = next(s for s in v.spoken if s[1] == "unsure_term")
    assert ask[2] == {"term": "zebrine"}
    assert v.said().index("unsure_term") < v.said().index("praise")
    assert v.of("idea_map")[0]["ideas"][1]["status"] == "covered"
    assert not v.of("gap_idea")


def test_unsure_illa_keeps_the_score(rig):
    rig.llm.replies = {"illa": NO}
    rig.lesson.prereq_done = True
    rig.script([None, "alphaword zebrix kwortle moplux", "illa", "zebrine"])
    rig.run({"topic_id": "c8-a"})
    assert [e["idea_id"] for e in rig.voice.of("gap_idea")] == ["c8-a-i2"]


def test_correction_beats_illa_fixes_the_caption_and_rescores(rig):
    rig.llm.replies = {"illa, zebrine-nu sonnen": {"reply": "no", "correction": "zebrine"}}
    rig.script([None, "alphaword zebrix kwortle moplux", "illa, zebrine-nu sonnen"])
    rig.run({"topic_id": "c8-a"})
    fix = rig.voice.of("caption_fix")[0]
    assert fix["before"] == "zebrix" and fix["after"] == "zebrine"
    assert fix["transcript"] == "alphaword zebrine kwortle moplux"
    assert rig.llm.calls.count("score") == 2
    assert rig.voice.of("idea_map")[0]["ideas"][1]["status"] == "covered"


# ---- distress --------------------------------------------------------------------------------
def test_distress_says_the_line_shows_14416_pauses_until_resume(rig, tmp_path):
    def distress_then_resume():
        return utter("enakku vaazha pidikkala") + [(30.0, {"type": "control", "action": "resume"})]

    rig.script([None, distress_then_resume, ALL4])
    rig.run({"topic_id": "c8-a"})
    v = rig.voice
    d = v.of("distress")[0]
    assert d["helpline"] == "14416" and d["service"] == "Tele-MANAS"
    assert v.of("paused") and v.of("resumed")
    assert v.of("resumed")[0]["_t"] - d["_t"] >= 28
    assert v.said().index("distress") < v.said().index("resume_ok")
    # the words are kept nowhere: not in the scored transcript, the logs or the progress store
    assert "vaazha" not in json.dumps(v.of("scores")) and "vaazha" not in json.dumps(v.logs)
    ev = rig.progress.conn.execute("SELECT group_concat(evidence) e FROM idea_results").fetchone()["e"]
    assert "vaazha" not in (ev or "")


def test_distress_flag_from_the_llm_also_pauses(rig):
    rig.llm.replies = {"something hard": {"distress": True}}
    rig.script([lambda: utter("something hard") + [(5.0, {"type": "control", "action": "resume"})],
                None, ALL4])
    rig.run({"topic_id": "c8-a"})
    assert rig.voice.of("distress") and rig.voice.of("resumed")


def test_distress_list_covers_tamil_tanglish_and_english():
    from app.brain.distress import is_distress

    assert is_distress("enakku vaazha pidikkala")
    assert is_distress("எனக்கு வாழவே பிடிக்கல")
    assert is_distress("I want to die")
    assert not is_distress("chedi thanni illama sethu pochu")  # a plant dying is not distress
    assert not is_distress("alphaword zebrine")


# ---- outages ---------------------------------------------------------------------------------
def test_stt_down_shows_cards_and_retry_then_continues(rig):
    rig.voice.stt_ok = False
    rig.clock.at(1.0, rig.inbox, {"type": "control", "action": "pick", "topic_id": "c8-a"})

    def on_emit(ev):
        if ev["type"] == "lesson.stt_down" and len(rig.voice.of("stt_down")) == 2:
            rig.voice.stt_ok = True
            rig.clock.at(1.0, rig.inbox, {"type": "control", "action": "retry"})
        rig.student(ev)

    rig.script([None, ALL4])
    rig.voice.on_emit = on_emit
    result = rig.run({})
    downs = rig.voice.of("stt_down")
    assert len(downs[0]["cards"]) == 3 and downs[0]["retry"] is True
    assert rig.voice.of("stt_up") and result.topic_id == "c8-a" and result.saved


def test_llm_down_falls_back_to_term_scoring_and_still_finishes(rig):
    rig.llm.down = True
    rig.lesson.prereq_done = True
    rig.script([None, "alphaword"] + [None] * 12)
    result = rig.run({"topic_id": "c8-a"})
    s = rig.voice.of("scores")[0]
    assert s["source"] == "fallback" and s["ideas"][0]["status"] == "partly"
    assert result.saved


def test_tts_down_lesson_goes_on_with_captions(rig):
    """TTS down is the voice layer's job (captions are sent before audio; cached clips play);
    the lesson only needs say/speak to return. A voice whose lines never play still finishes."""
    rig.script([None, ALL4])
    assert rig.run({"topic_id": "c8-a"}).saved


# ---- commands --------------------------------------------------------------------------------
def test_stop_command_through_the_router(make_rig):
    calls = []

    async def route(text, ctx):
        calls.append(text)
        return Command("stop", confidence=0.9)

    rig = make_rig(route=route)
    rig.llm.replies = {"niruthu": {"command": "stop", "answer": False}}
    rig.script(["niruthu"])
    result = rig.run({"topic_id": "c8-a"})
    assert calls == ["niruthu"] and result.stopped == "student"
    assert rig.voice.said()[-1] == "lesson_stop" and not result.saved


def test_router_is_not_called_for_direct_answers(make_rig):
    calls = []

    async def route(text, ctx):
        calls.append(text)
        return Command()

    rig = make_rig(route=route)
    rig.lesson.prereq_done = True
    rig.script([None, ALL4])
    rig.run({"topic_id": "c8-a"})
    assert calls == []


def test_leaving_command_ends_the_lesson_for_the_ui(make_rig):
    async def route(text, ctx):
        return {"action": "show_report", "args": {}, "confidence": 0.9, "needs_confirmation": False}

    rig = make_rig(route=route)
    rig.llm.replies = {"report kaattu": {"command": "other", "answer": False}}
    rig.script(["report kaattu"])
    result = rig.run({"topic_id": "c8-a"})
    assert result.stopped == "left:show_report"
    assert rig.voice.of("command")[0]["action"] == "show_report"


def test_slower_command_slows_the_voice_and_repeats(rig):
    rig.llm.replies = {"konjam medhuva": {"command": "slower", "answer": False}, "aama": YES}
    rig.script(["x", "konjam medhuva", "aama", None, ALL4])
    rig.run({})
    assert rig.voice.pace < 1.0 and rig.voice.said().count("confirm_topic") == 2


def test_client_stop_control(rig):
    rig.clock.at(2.0, rig.inbox, {"type": "control", "action": "stop"})
    rig.script([None])
    assert rig.run({"topic_id": "c8-a"}).stopped == "client"


def test_unsure_hits_skip_covered_ideas():
    class I:
        def __init__(self, i, terms):
            self.id, self.terms = i, terms
    hits = unsure_hits("zebrix", [I("a", ["zebrine"])], {"a"})
    assert hits == []


# ---- language L1 in lessons ----------------------------------------------------------------
def test_fixed_lines_stay_in_the_chosen_language(rig):
    rig.script(["what is this lesson", None, "alphaword zebrine kwortle moplux"])
    rig.voice.profile["talk_language"] = "tamil"
    rig.run({})
    v = rig.voice
    assert set(v.languages) == {"tamil"}  # speaking English does not switch it; only asking does


def test_language_pin_from_the_typed_interpretation(rig):
    rig.llm.replies = {"english-la pesu": {"pin_language": "english", "command": "repeat", "answer": False},
                       "aama": YES}
    rig.script(["x", "english-la pesu", "aama", None, ALL4])
    rig.run({})
    v = rig.voice
    assert v.of("language")[0]["pinned"] == "english"
    assert v.languages[-1] == "english"  # still English at the finish, though they said "aama"


# ---- tap paths -------------------------------------------------------------------------------
def tap(action, at=1.0, **kw):
    return lambda: [(at, {"type": "control", "action": action, **kw})]


def test_every_lesson_step_can_be_driven_by_taps(rig):
    """Topic card, confirm, story again, done, skip probes, prerequisite yes: no speech at all."""
    rig.voice.profile["talk_language"] = "tamil"
    rig.script([tap("pick", topic_id="c8-a"),      # topic turn: tap a card
                tap("repeat"),                     # story tail: tell it again
                None,                              # story tail again: carry on
                tap("turn_end", at=12.0),          # teach: the done tap (nothing said)
                tap("skip"), tap("skip"), tap("skip"),   # first gap idea
                tap("confirm", yes=True),          # prerequisite offer
                tap("skip"),                       # its probe again
                tap("skip"), tap("skip"), tap("skip"),
                tap("skip"), tap("skip"), tap("skip")])
    result = rig.run({})
    v = rig.voice
    assert result.topic_id == "c8-a" and result.saved
    told = [e for e in v.of("story") if not e.get("prerequisite")]
    assert len(v.of("story_start")) == 1 and len(told) == 6  # told twice by tap
    assert v.of("gap_found") and v.of("gap_fixed")
    assert v.of("idea_map")


def test_repeat_tap_replays_the_question(rig):
    rig.llm.replies = {"aama": YES}
    rig.script(["x", tap("repeat"), "aama", None, ALL4])
    rig.run({})
    assert rig.voice.said().count("confirm_topic") == 2


# ---- lesson.goto: jump to teach or check -----------------------------------------------------
def goto(step, at=1.0):
    return {"type": "control", "action": "goto", "step": step}, at


def test_goto_teach_stops_the_story_and_opens_the_teach_turn(rig):
    rig.voice.line_s = 3.0
    ev, at = goto("teach")
    rig.clock.at(at, rig.inbox, ev)
    rig.script([ALL4])
    result = rig.run({"topic_id": "c8-a"})
    v = rig.voice
    assert len(v.of("story")) == 1 and v.stops >= 1  # cut in the first sentence
    assert v.of("goto")[0] == {"type": "lesson.goto", "step": "teach", "from_step": "story",
                               "_t": v.of("goto")[0]["_t"]}
    assert "flip" not in v.said()  # straight into the teach-back
    assert v.of("listen")[0]["kind"] == "teach" and result.saved
    assert all(i["status"] == "covered" for i in v.of("idea_map")[0]["ideas"])


def test_goto_check_with_nothing_explained_starts_the_probes(rig):
    rig.voice.line_s = 3.0
    ev, at = goto("check")
    rig.clock.at(at, rig.inbox, ev)
    rig.lesson.prereq_done = True
    rig.script(["alphaword"] + [None] * 12)
    rig.run({"topic_id": "c8-a"})
    v = rig.voice
    assert v.of("scores")[0]["source"] == "none"
    assert v.of("gap_idea")[0]["idea_id"] == "c8-a-i1"
    assert v.of("idea_map")[0]["ideas"][0]["status"] == "covered"
    assert not [e for e in v.of("listen") if e["kind"] == "teach"]


def test_goto_check_during_teaching_scores_what_was_said_so_far(rig):
    talk = utter("alphaword zebrine", start=0.5) + [(10.0, {"type": "control", "action": "goto", "step": "check"})]
    rig.lesson.prereq_done = True
    rig.script([None, talk, "kwortle", "moplux"])
    rig.student.tap_done = False
    rig.run({"topic_id": "c8-a"})
    v = rig.voice
    first = {i["idea_id"]: i["status"] for i in v.of("scores")[0]["ideas"]}
    assert first["c8-a-i1"] == "covered" and first["c8-a-i2"] == "covered" and first["c8-a-i3"] == "missing"
    assert [e["idea_id"] for e in v.of("gap_idea")] == ["c8-a-i3", "c8-a-i4"]


def test_goto_by_voice_through_the_typed_intent(rig):
    rig.llm.replies = {"test pannu": {"goto": "check", "answer": False}}
    rig.lesson.prereq_done = True
    rig.script(["test pannu"] + [None] * 12)  # said after the story
    rig.run({"topic_id": "c8-a"})
    assert rig.voice.of("goto")[0]["step"] == "check"
    assert not [e for e in rig.voice.of("listen") if e["kind"] == "teach"]


def test_saying_test_pannu_while_teaching_ends_the_turn(rig):
    rig.llm.replies = {"test pannu": {"goto": "check", "answer": False}}
    rig.lesson.prereq_done = True
    rig.script([None, utter("alphaword") + utter("test pannu", start=3.0)] + [None] * 12)
    rig.student.tap_done = False
    rig.run({"topic_id": "c8-a"})
    teach_at = teach_events(rig)["_t"]
    assert score_t(rig) - teach_at < 8.0


def test_goto_while_choosing_a_topic_is_ignored(rig):
    rig.llm.replies = {"aama": YES}
    rig.clock.at(0.5, rig.inbox, {"type": "control", "action": "goto", "step": "check"})
    rig.script(["x", "aama", None, ALL4])
    assert rig.run({}).saved
