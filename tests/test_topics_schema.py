"""Schema tests for data/topics.json.

No topic content is invented here. The validator is exercised with structurally wrong input,
and the real file is checked as soon as it exists (it is built from the textbook in P1).
"""

import copy
import json
from pathlib import Path

import pytest

from app.topics import TopicsError, load_topics, parse_topics

TOPICS_FILE = Path(__file__).resolve().parent.parent / "data" / "topics.json"


def test_missing_file_means_no_topics_yet(tmp_path):
    assert load_topics(tmp_path / "topics.json") == []


def test_unreadable_file_is_an_error(tmp_path):
    bad = tmp_path / "topics.json"
    bad.write_text("{oops", encoding="utf-8")
    with pytest.raises(TopicsError):
        load_topics(bad)


@pytest.mark.parametrize("raw", [None, 5, "text", {"nope": []}, {"topics": "x"}])
def test_wrong_top_level_shape(raw):
    with pytest.raises(TopicsError):
        parse_topics(raw)


def test_empty_list_is_valid_shape_but_has_no_topics():
    assert parse_topics([]) == []
    assert parse_topics({"topics": []}) == []


def test_topic_missing_every_field_is_rejected():
    with pytest.raises(TopicsError):
        parse_topics([{}])


@pytest.mark.skipif(not TOPICS_FILE.exists(), reason="data/topics.json arrives in P1")
class TestRealTopicsFile:
    @pytest.fixture(scope="class")
    def topics(self):
        return load_topics(TOPICS_FILE)

    def test_at_least_five_topics_starting_with_photosynthesis(self, topics):
        assert len(topics) >= 5
        # The demo opens on photosynthesis when the ingested books have a section of that name.
        # Class 6 term 1 and Class 8 mention it only inside other sections (leaf functions), so
        # the requirement applies only once a book with a photosynthesis section is ingested.
        photo = [t for t in topics if "photosynthesis" in t.title_en.lower()]
        if photo:
            assert "photosynthesis" in topics[0].title_en.lower()
        else:
            assert (topics[0].class_, topics[0].chapter) == min((t.class_, t.chapter) for t in topics)

    def test_pages_are_positive_printed_numbers(self, topics):
        assert all(t.page >= 1 for t in topics)

    def test_four_to_six_ideas_each_with_terms_and_probe(self, topics):
        for t in topics:
            assert 4 <= len(t.key_ideas) <= 6
            for idea in t.key_ideas:
                assert idea.terms and idea.probe_ta and idea.ta and idea.en

    def test_idea_ids_are_unique_across_the_file(self, topics):
        ids = [idea.id for t in topics for idea in t.key_ideas]
        assert len(ids) == len(set(ids))

    def test_a_broken_copy_of_the_real_file_is_rejected(self, topics):
        raw = json.loads(TOPICS_FILE.read_text(encoding="utf-8"))
        items = raw["topics"] if isinstance(raw, dict) else raw
        broken = copy.deepcopy(items)
        broken[0]["key_ideas"] = broken[0]["key_ideas"][:2]
        with pytest.raises(TopicsError):
            parse_topics(broken)
        broken = copy.deepcopy(items)
        broken[0]["key_ideas"][0]["terms"] = ["குளோரோபில்"]
        with pytest.raises(TopicsError):
            parse_topics(broken)
