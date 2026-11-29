"""A doubt about one exercise is explained from THAT exercise's own row, never from a free search
on its stem. Class 9, unit 1, part I, Q1 is printed as just "Choose the correct one." with four
orderings of mm, cm, m and km; a search on that stem once landed on a space-station page."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.explain.api import get_ladder_factory, reset_ladders
from app.explain.ladder import Ladder
from app.explain.types import Source
from app.main import create_app
from app.security.ratelimit import default_limiter

from ..explain.conftest import OK, FakeLLM, jl, sci
from ..helpers import ORIGIN, sign_up

EXERCISES = {"book_id": "c09-sci-en", "class": 9, "medium": "en", "subject": "science", "units": [
    {"unit_no": 1, "parts": [{"part_no": 1, "title": "Choose the correct answer.", "kind": "mcq", "options": [],
                              "questions": [{"q_no": 1, "text": "Choose the correct one.", "page": 11, "options": [
                                  "mm< cm < m < km", "mm > cm > m > km", "km < m < cm < mm", "mm > m> cm> km"]}]}]}]}
LENGTH = {"id": "c9-1.2", "class": 9, "chapter": 1, "subject": "science", "title_en": "Measuring length",
          "title_ta": "நீளம் அளத்தல்", "page": 3,
          "key_ideas": [{"id": "c9-1.2-i1", "en": "A millimetre is smaller than a centimetre, which is smaller than a metre and a kilometre.",
                         "evidence": "1 km = 1000 m, 1 m = 100 cm and 1 cm = 10 mm.", "page": 3}],
          "exercise_questions": [{"id": "x", "text": "Choose the correct one.", "unit_no": 1, "part_no": 1, "q_no": 1}]}
SPACE = Source(id="en-c9-12.4-02", text="The International Space Station orbits the Earth.", page=180,
               topic_id="c9-12.4", klass=9, medium="en")
TOPICS = {"c9-1.2": LENGTH, "c9-12.4": {"id": "c9-12.4", "class": 9, "title_en": "International Space Station", "page": 180}}
SAY = sci("Millimetre dhaan chinna alavu, kilometre dhaan periya alavu.",
          ("A millimetre is smaller than a centimetre", "c9-1.2-i1"))


class StemSearch:
    """The normal retriever's behaviour on the bare stem: the space-station page."""

    def __init__(self):
        self.queries = []

    def search(self, query, *, klass, medium, k=4):
        self.queries.append(query)
        return [SPACE], True

    def topic(self, topic_id):
        return TOPICS.get(topic_id)

    def topic_for(self, source):
        return TOPICS.get(source.topic_id)

    def idea_sources(self, topic_id, idea_id=None):
        return []


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("KT_NO_DOTENV", "1")
    default_limiter.reset()
    reset_ladders()
    d = tmp_path / "data"
    (d / "exercises").mkdir(parents=True)
    (d / "packs").mkdir()
    (d / "exercises" / "c09-sci-en.json").write_text(json.dumps(EXERCISES), encoding="utf-8")
    (d / "packs" / "c9-1.2.json").write_text(json.dumps(LENGTH), encoding="utf-8")
    app = create_app(load_settings({"DATA_DIR": str(d), "LOG_DIR": str(tmp_path / "logs"),
                                    "DB_PATH": str(tmp_path / "state" / "app.db")}))
    llm = FakeLLM(jl(OK, SAY, {"t": "check", "text": "Edhu periyadhu?"}))
    search = StemSearch()
    app.dependency_overrides[get_ladder_factory] = lambda: (lambda p: Ladder(p, retriever=search, llm=llm))
    return sign_up(TestClient(app), klass=9), llm, search


def _sources_given(llm):
    return "\n".join(m[1]["content"] for kind, m in llm.calls if kind in ("gen", "stream"))


def test_the_card_for_class9_unit1_part1_q1_is_built_from_that_question(setup):
    client, llm, search = setup
    res = client.post("/api/explain", json={"question": "Choose the correct one.",
                                            "exercise": {"unit_no": 1, "part_no": 1, "q_no": 1}}, headers=ORIGIN)
    assert res.status_code == 200, res.text
    body = res.json()
    card = body["card"]
    assert card["title"] in ("Measuring length", "நீளம் அளத்தல்")
    assert "Space" not in json.dumps(body)
    assert card["short_answer"] == SAY["text"]
    assert [s["topic_id"] for s in card["sources"]] == ["c9-1.2"]
    given = _sources_given(llm)
    assert "mm< cm < m < km" in given and "International Space Station" not in given
    assert search.queries == []  # no free search at all


def test_a_typed_doubt_keeps_the_exercise_as_context(setup):
    client, llm, _search = setup
    client.post("/api/explain", json={"question": "why is km the biggest?",
                                      "exercise": {"unit_no": 1, "part_no": 1, "q_no": 1}}, headers=ORIGIN)
    given = _sources_given(llm)
    assert "Choose the correct one." in given and "why is km the biggest?" in given


def test_an_unknown_exercise_is_404(setup):
    client, *_ = setup
    res = client.post("/api/explain", json={"question": "x", "exercise": {"unit_no": 2, "part_no": 1, "q_no": 1}},
                      headers=ORIGIN)
    assert res.status_code == 404
