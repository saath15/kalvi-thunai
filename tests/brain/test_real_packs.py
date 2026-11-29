"""The lesson on the REAL Class 8 packs in data/ (built from the state board textbook).

The student's speech here is assembled from each idea's own book terms, so nothing is invented;
the LLM is faked (an idea counts as covered when one of its book terms is said)."""

import json

import pytest

from app.book.store import BookStore
from app.brain.content import Library
from app.config import ROOT

from .conftest import Rig

DATA = ROOT / "data"
pytestmark = pytest.mark.skipif(not (DATA / "topics.json").exists(), reason="real packs not present")

YES = {"reply": "yes"}


@pytest.fixture(scope="module")
def real_library():
    return Library(BookStore(DATA), index_getter=lambda: None)  # titles only: no model load


def topics_with_story():
    doc = json.loads((DATA / "topics.json").read_text(encoding="utf-8"))
    out = []
    for t in doc["topics"]:
        pack = json.loads((DATA / t["pack"]).read_text(encoding="utf-8"))
        if pack.get("story_bank"):
            out.append(t["id"])
    return out


def term_scores(topic):
    def scores(transcript, ids):
        low = transcript.lower()
        out = []
        for iid in ids:
            idea = topic.idea(iid)
            said = [t for t in idea.terms if t.lower() in low]
            out.append({"idea_id": iid, "status": "covered" if said else "missing",
                        "evidence": said[0] if said else ""})
        return out
    return scores


def real_rig(real_library, progress, topic_id):
    rig = Rig(real_library, progress)
    topic = real_library.topic(topic_id)
    rig.llm.scores = term_scores(topic)
    return rig, topic


def test_real_topics_index_has_4_to_6_ideas_per_topic(real_library):
    assert len(real_library.entries) >= 50
    for e in real_library.entries:
        assert e["class"] in (6, 7, 8, 9, 10) and 4 <= len(e["key_ideas"]) <= 6 and e["page"]
    assert {e["class"] for e in real_library.entries} >= {8}  # Class 8 is always there


def test_six_demo_topics_have_stories_covering_3_or_4_ideas(real_library):
    ids = topics_with_story()
    assert len(ids) >= 6
    for tid in ids:
        t = real_library.topic(tid)
        assert 3 <= len(t.covers(0)) <= 4 and set(t.covers(0)) <= set(t.idea_ids)


def test_real_lesson_with_story_end_to_end(real_library, progress):
    rig, topic = real_rig(real_library, progress, "c8-19.6")  # Muscles: story + prerequisites
    first_two = " ".join(topic.ideas[0].terms[:1] + topic.ideas[1].terms[:1])
    answers = [" ".join(i.terms) for i in topic.ideas[2:5]]
    rig.llm.replies = {"aama": YES}
    rig.script(["muscles pathi puriyala", "aama", None, f"naan sollren {first_two} apdi"] + answers)
    rig.lesson.library = real_library
    result = rig.run()
    v = rig.voice
    assert result.topic_id == "c8-19.6"
    confirm = next(s for s in v.spoken if s[1] == "confirm_topic")
    assert confirm[2] == {"page": str(topic.page), "topic": topic.title_ta}
    story = v.of("story")
    assert [e["text"] for e in story] == [s["ta"] for s in topic.story(0)]
    assert v.of("story_start")[0]["covers"] == topic.covers(0)
    first = {i["idea_id"]: i["status"] for i in v.of("scores")[0]["ideas"]}
    assert set(first) == set(topic.idea_ids)  # scored against ALL ideas, not just the story's
    assert first[topic.ideas[0].id] == "covered" and first[topic.ideas[2].id] == "missing"
    told = {e["idea_id"]: e["told"] for e in v.of("gap_kind")}
    for iid, was_told in told.items():
        assert was_told == (iid in topic.covers(0))
    probes = [s[1] for s in v.spoken if s[0] == "speak" and s[1] in {i.probe_ta for i in topic.ideas}]
    assert probes[0] == topic.ideas[2].probe_ta
    imap = v.of("idea_map")[0]
    assert imap["page"] == topic.page
    greener = sum(i["status"] == "covered" for i in imap["ideas"])
    assert greener > sum(i["first_status"] == "covered" for i in imap["ideas"])
    assert result.saved


def test_real_topic_without_story_tells_its_first_ideas_then_teaches(real_library, progress):
    no_story = next(e["id"] for e in real_library.entries if e["id"] not in topics_with_story())
    rig, topic = real_rig(real_library, progress, no_story)
    rig.script([None, " ".join(t for i in topic.ideas for t in i.terms)])
    result = rig.run({"topic_id": no_story})
    texts = [e["text"] for e in rig.voice.of("story")]
    assert texts == [i.ta for i in topic.ideas[:3]]
    assert result.saved and all(i["status"] == "covered" for i in rig.voice.of("idea_map")[0]["ideas"])


def test_real_early_class_gap_points_at_a_real_prerequisite(real_library, progress):
    rig, topic = real_rig(real_library, progress, "c8-19.6")
    said = " ".join(t for i in topic.ideas[:5] for t in i.terms)
    rig.llm.replies = {"aama": YES}
    # the last idea is never explained: three probes go unanswered, then the prerequisite
    rig.script([None, said, None, None, None, "aama"] + [None] * 4)
    rig.run({"topic_id": "c8-19.6"})
    gap = rig.voice.of("gap_found")
    assert gap, "a prerequisite should be offered for the missed idea"
    pre_ids = {p["section_id"] for p in topic.prerequisites}
    assert gap[0]["prerequisite"]["id"] in pre_ids
    assert gap[0]["label"].startswith("Class 8 > ")
    assert rig.progress.conn.execute("SELECT fixed_at FROM gaps").fetchone()["fixed_at"] is not None


def test_real_topic_finder_by_title(real_library):
    cards = real_library.find("muscles pathi puriyala", {"class": 8, "medium": "tamil"})
    assert cards and cards[0]["id"] == "c8-19.6"
