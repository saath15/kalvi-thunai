"""The lesson on the explanation ladder port (app/explain interface, faked here: placeholder
text only, same methods and fields as docs/api-explain.md)."""

from types import SimpleNamespace

from .conftest import utter

YES = {"reply": "yes"}


class Ladder:
    """Mirrors app.explain.FakeLadder: start / simpler / level, Explanation-shaped results."""

    made: list = []

    def __init__(self, profile, refuse=None):
        self.profile, self.level, self.refuse = profile, 0, refuse
        self.calls: list = []
        Ladder.made.append(self)

    def _exp(self):
        lvl = self.level
        steps = [SimpleNamespace(index=i, sentences=[f"[step {i} L{lvl}]"], check="புரிஞ்சுதா?",
                                 about="c7-x" if lvl == 4 else None)
                 for i in (1, 2)] if lvl >= 3 else []
        return SimpleNamespace(level=lvl, level_name={1: "book", 2: "everyday", 3: "child",
                                                       4: "break_down"}[lvl],
                               sentences=[f"[L{lvl} s1]", f"[L{lvl} s2]"], steps=steps,
                               citations=[SimpleNamespace(page=42, chunk_id="ch-1", topic_id="c8-a")],
                               check_question=f"[check L{lvl}]", honest_refusal=False,
                               refusal=self.refuse, nearest_topic=None, verified=True)

    def start(self, question=None, *, idea=None):
        self.calls.append(("start", question, idea))
        self.level = 1
        return self._exp()

    def simpler(self):
        self.calls.append(("simpler",))
        self.level = min(4, self.level + 1)
        return self._exp()


def with_ladder(rig, refuse=None):
    made = []

    def factory(profile):
        lad = Ladder(profile, refuse)
        made.append(lad)
        return lad

    rig.lesson.ladder_factory = factory
    return made


def spoken_texts(rig):
    return [s[1] for s in rig.voice.spoken if s[0] == "speak"]


def test_gap_reask_and_mini_story_come_from_ladder_levels_2_and_3(rig):
    made = with_ladder(rig)
    rig.lesson.prereq_done = True
    rig.script([None, "alphaword zebrine kwortle", None, None, "moplux"])
    rig.run({"topic_id": "c8-a"})
    lad = made[0]
    assert lad.calls[0] == ("start", None, ("c8-a", "c8-a-i4"))
    ex = rig.voice.of("explain")
    assert [e["level"] for e in ex] == [2, 3]
    assert ex[0]["pages"] == [42] and ex[0]["citations"][0]["page"] == 42
    assert ex[0]["can_simplify"] is True
    texts = spoken_texts(rig)
    assert "[L2 s1]" in texts and "[check L2]" in texts
    assert "[step 1 L3]" in texts and "புரிஞ்சுதா?" in texts and "[check L3]" in texts
    assert "reask_probe" not in rig.voice.said() and not rig.voice.of("mini_story")
    # the check question's answer is scored like a probe: understood -> covered
    assert rig.voice.of("idea_map")[0]["ideas"][3]["status"] == "covered"


def test_puriyala_goes_one_level_down_for_the_current_idea(rig):
    made = with_ladder(rig)
    rig.lesson.prereq_done = True
    rig.llm.replies = {"puriyala": {"command": "not_understood", "answer": False}}
    rig.script([None, "alphaword zebrine kwortle", "puriyala", "moplux"])
    rig.run({"topic_id": "c8-a"})
    lad = made[0]
    assert lad.calls == [("start", None, ("c8-a", "c8-a-i4")), ("simpler",)]
    assert rig.voice.of("simpler")[0]["idea_id"] == "c8-a-i4"
    assert rig.voice.of("explain")[0]["level"] == 2
    texts = spoken_texts(rig)
    assert texts.index("[check L2]") > texts.index("[L2 s1]")


def test_router_not_understood_action_goes_to_the_ladder(make_rig):
    from app.brain.commands import Command

    async def route(text, ctx):
        return Command("not_understood", confidence=0.9)

    rig = make_rig(route=route)
    with_ladder(rig)
    rig.lesson.prereq_done = True
    rig.llm.replies = {"innum easy-a sollu": {"command": "other", "answer": False}}
    rig.script([None, "alphaword zebrine kwortle", "innum easy-a sollu", "moplux"])
    rig.run({"topic_id": "c8-a"})
    assert rig.voice.of("explain")[0]["level"] == 2


def test_simpler_button_control(rig):
    with_ladder(rig)
    rig.lesson.prereq_done = True
    rig.script([None, "alphaword zebrine kwortle",
                lambda: [(1.0, {"type": "control", "action": "simpler"})], "moplux"])
    rig.run({"topic_id": "c8-a"})
    assert rig.voice.of("simpler") and rig.voice.of("explain")[0]["level"] == 2


def test_early_class_gap_uses_ladder_level_4(rig):
    with_ladder(rig)
    rig.llm.replies = {"aama": YES}
    rig.script([None, "alphaword zebrine kwortle", None, None, None, "aama", "moplux"])
    rig.run({"topic_id": "c8-a"})
    ex = rig.voice.of("explain")
    assert [e["level"] for e in ex] == [2, 3, 4]
    assert ex[-1]["prerequisite"] == "c7-x" and ex[-1]["steps"][0]["about"] == "c7-x"
    assert rig.voice.of("gap_fixed")
    assert not [e for e in rig.voice.of("story") if e.get("prerequisite")]  # no pack story needed


def test_ladder_distress_refusal_goes_to_tele_manas(rig):
    with_ladder(rig, refuse="distress")
    rig.lesson.prereq_done = True
    student = rig.script([None, "alphaword zebrine kwortle", None, None, None, None])

    def on_emit(ev):
        if ev["type"] == "lesson.paused":
            rig.control(2.0, "resume")
        student(ev)

    rig.voice.on_emit = on_emit
    rig.run({"topic_id": "c8-a"})
    assert rig.voice.of("distress")[0]["helpline"] == "14416"
    assert not rig.voice.of("explain")


def test_no_ladder_falls_back_to_own_lines(rig):
    rig.lesson.prereq_done = True
    rig.script([None, "alphaword zebrine kwortle", None, None, None])
    rig.run({"topic_id": "c8-a"})
    assert "reask_probe" in rig.voice.said() and rig.voice.of("mini_story")


def test_ladder_failure_is_not_fatal(rig):
    class Broken:
        level = 0

        def start(self, *a, **k):
            raise RuntimeError("down")

    rig.lesson.ladder_factory = lambda p: Broken()
    rig.lesson.prereq_done = True
    rig.script([None, "alphaword zebrine kwortle", None, None, None])
    assert rig.run({"topic_id": "c8-a"}).saved
    assert "reask_probe" in rig.voice.said()


def test_utter_is_importable():
    assert utter("x")
