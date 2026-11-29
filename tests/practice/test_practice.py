"""Practice API: book exercises and the no-LLM quiz, on the real packs (data/topics.json,
data/packs) and the locally built data/exercises. The student is a throwaway test sign-up."""

import json

import pytest
from fastapi.testclient import TestClient

from app.book.store import BookStore
from app.config import ROOT, load_settings
from app.main import create_app
from app.practice.quiz import TYPES, QuizBuilder
from app.security.ratelimit import default_limiter

from ..helpers import ORIGIN, sign_up

DATA = ROOT / "data"
pytestmark = pytest.mark.skipif(not (DATA / "topics.json").exists(), reason="real packs not present")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("KT_NO_DOTENV", "1")
    monkeypatch.setenv("KT_NO_WARMUP", "1")
    default_limiter.reset()
    app = create_app(load_settings({"DATA_DIR": str(DATA), "LOG_DIR": str(tmp_path / "logs"),
                                    "DB_PATH": str(tmp_path / "state" / "app.db")}))
    return sign_up(TestClient(app), klass=8, medium="english")


@pytest.fixture
def anon_dir_client(tmp_path, monkeypatch):
    """A server with no data/exercises at all."""
    monkeypatch.setenv("KT_NO_DOTENV", "1")
    monkeypatch.setenv("KT_NO_WARMUP", "1")
    default_limiter.reset()
    d = tmp_path / "data"
    d.mkdir()
    app = create_app(load_settings({"DATA_DIR": str(d), "LOG_DIR": str(tmp_path / "logs"),
                                    "DB_PATH": str(tmp_path / "state" / "app.db")}))
    return sign_up(TestClient(app), klass=8, medium="english")


# ---- exercises ---------------------------------------------------------------------------
def test_exercises_absent_answers_available_false(anon_dir_client):
    body = anon_dir_client.get("/api/exercises", headers=ORIGIN).json()
    assert body["available"] is False and body["reason"]


needs_ex = pytest.mark.skipif(not (DATA / "exercises").exists(), reason="data/exercises not built locally")


@needs_ex
def test_exercises_units_parts_questions_and_one_question(client):
    units = client.get("/api/exercises", headers=ORIGIN).json()
    assert units["available"] and units["class"] == 8 and units["medium"] == "en"
    assert any(u["unit_no"] == 1 and u["questions"] > 0 for u in units["units"])
    parts = client.get("/api/exercises?unit=1", headers=ORIGIN).json()["parts"]
    assert parts[0] == {"part_no": 1, "title": "Choose the best answer.", "kind": "mcq",
                        "questions": parts[0]["questions"]}
    part = client.get("/api/exercises?unit=1&part=1", headers=ORIGIN).json()
    assert part["questions"][0]["options"] == ["CGS", "MKS", "FPS", "SI"] and part["questions"][0]["page"] == 9
    one = client.get("/api/exercises?unit=1&part=1&q=1", headers=ORIGIN).json()
    assert one["available"] and one["found"] and one["match"]["q_no"] == 1
    assert client.get("/api/exercises?unit=39", headers=ORIGIN).status_code == 404
    assert client.get("/api/exercises?class=9", headers=ORIGIN).status_code == 403


@needs_ex
def test_exercises_never_claim_an_answer(client):
    one = client.get("/api/exercises?unit=1&part=1&q=1", headers=ORIGIN).json()
    assert "answer" not in json.dumps(one["match"]).lower().replace("best answer", "")


# ---- quiz --------------------------------------------------------------------------------
def _right(store, q):
    """The correct option's text must come straight from the pack."""
    builder = QuizBuilder(store)
    qn = builder.from_id(q["id"])
    right = next(o for o in qn.options if o["id"] == qn.correct)
    topic = store.by_id[qn.topic["id"]]
    if qn.type == "topic_idea":
        idea = next(i for i in topic["key_ideas"] if i["id"] == qn.idea_id)
        assert (right["text_en"], right["text_ta"]) == (idea["en"], idea["ta"])
    elif qn.type == "term_idea":
        idea = next(i for i in topic["key_ideas"] if i["id"] == qn.idea_id)
        assert right["text_en"] == idea["en"]
        term = q["prompt_en"].split('"')[1]
        assert term in idea["terms"]
        for o in qn.options:  # no other option is also about that term by its own terms
            if o["id"] != qn.correct:
                others = [i for t in store.topics for i in t["key_ideas"] if i["en"] == o["text_en"]]
                assert all(term.lower() not in [x.lower() for x in i["terms"]] for i in others)
    else:
        term = q["prompt_en"].split('"')[1]
        pack_terms = [t for t in store.pack(topic["id"])["terms"] if t["en"] == term]
        assert pack_terms and all(t["ta"] == right["text_ta"] for t in pack_terms)
    texts = [(o["text_en"], o["text_ta"]) for o in qn.options]
    assert len(set(texts)) == len(texts) and 3 <= len(texts) <= 4
    return qn


def test_quiz_questions_have_pack_answers(client):
    store = BookStore(DATA)
    body = client.get("/api/quiz?count=8", headers=ORIGIN).json()
    assert body["source"] == "first" and 1 <= body["count"] <= 8
    for q in body["questions"]:
        assert q["type"] in TYPES
        assert "correct" not in json.dumps(q)  # the answer stays on the server
        _right(store, q)


def test_quiz_answer_records_progress_and_revisits(client):
    store = BookStore(DATA)
    q = next(x for x in client.get("/api/quiz?count=5", headers=ORIGIN).json()["questions"] if x["type"] != "term_tamil")
    qn = QuizBuilder(store).from_id(q["id"])
    wrong = next(o["id"] for o in qn.options if o["id"] != qn.correct)
    res = client.post("/api/quiz/answer", headers=ORIGIN, json={"question_id": q["id"], "choice": wrong}).json()
    assert res["correct"] is False and res["correct_option"] == qn.correct
    assert res["revisit_scheduled"] is True and res["mastery"] == 0.1
    res = client.post("/api/quiz/answer", headers=ORIGIN, json={"question_id": q["id"], "choice": qn.correct}).json()
    assert res["correct"] is True and res["mastery"] > 0.1 and res["revisit_scheduled"] is False
    # the weak idea now leads the next quiz
    nxt = client.get("/api/quiz?count=3", headers=ORIGIN).json()
    assert nxt["source"] == "weak" and nxt["questions"][0]["topic_id"] == qn.topic["id"]


def test_quiz_answer_rejects_bad_ids_and_choices(client):
    assert client.post("/api/quiz/answer", headers=ORIGIN,
                       json={"question_id": "zz:x:y:1", "choice": "a"}).status_code == 400
    q = client.get("/api/quiz?count=1", headers=ORIGIN).json()["questions"][0]
    assert client.post("/api/quiz/answer", headers=ORIGIN,
                       json={"question_id": q["id"], "choice": "z"}).status_code == 400


def test_quiz_never_uses_book_exercise_mcqs():
    assert set(TYPES) == {"term_idea", "topic_idea", "term_tamil"}


def test_every_buildable_question_on_a_real_chapter_is_correct_by_construction():
    store = BookStore(DATA)
    builder = QuizBuilder(store)
    topics = [t for t in store.topics if t["class"] == 8][:12]
    n = 0
    for t in topics:
        for idea in t["key_ideas"]:
            for qtype in ("term_idea", "topic_idea"):
                q = builder.build(qtype, t["id"], idea["id"], 7)
                if q is not None:
                    _right(store, q.public() | {"id": q.id})
                    n += 1
        for k in range(len(store.pack(t["id"]).get("terms") or [])):
            q = builder.build("term_tamil", t["id"], str(k), 3)
            if q is not None:
                _right(store, q.public() | {"id": q.id})
                n += 1
    assert n > 20
