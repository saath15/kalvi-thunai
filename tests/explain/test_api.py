import json

import pytest
from fastapi.testclient import TestClient

from app.config import load_settings
from app.explain.api import get_ladder_factory, reset_ladders
from app.explain.ladder import Ladder
from app.main import create_app

from ..auth.conftest import ORIGIN, class9
from .conftest import OK, FakeLLM, FakeRetriever, jl, sci

GOOD = sci("ஜோர்ப் ஏழு ப்ளிப் வைத்திருக்கும்.", ("the zorb unit holds seven blips", "chunk-a"))
CHECK = {"t": "check", "text": "எத்தனை?"}


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("KT_NO_DOTENV", "1")
    monkeypatch.delenv("AUTH_ALLOWED_ORIGINS", raising=False)
    reset_ladders()
    app = create_app(load_settings({"DATA_DIR": str(tmp_path / "data"), "LOG_DIR": str(tmp_path / "logs"),
                                    "DB_PATH": str(tmp_path / "state" / "app.db")}))
    llm = FakeLLM(jl(OK, GOOD, CHECK))
    made = []

    def factory(profile):
        lad = Ladder(profile, retriever=FakeRetriever(), llm=llm)
        made.append((profile, lad))
        return lad
    app.dependency_overrides[get_ladder_factory] = lambda: factory
    return TestClient(app), llm, made


def test_needs_session_and_same_origin(setup):
    c, *_ = setup
    assert c.post("/api/explain", json={"question": "q"}, headers=ORIGIN).status_code == 401
    assert c.post("/api/explain", json={"question": "q"},
                  headers={"Origin": "https://evil.example"}).status_code == 403


def test_explain_then_simpler_then_check(setup):
    c, llm, made = setup
    assert c.post("/api/profiles", json=class9(), headers=ORIGIN).status_code == 201
    assert c.post("/api/explain/simpler", headers=ORIGIN).status_code == 409
    r = c.post("/api/explain", json={"question": "zorb?"}, headers=ORIGIN)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["level"] == 1 and body["sentences"][0] == GOOD["text"]
    assert body["card"]["short_answer"] == GOOD["text"] and body["citations"][0]["page"] == 42
    # the server's profile, never the client's
    assert made[0][0] == {"id": made[0][0]["id"], "display_name": "Meena Kumar", "class": 9,
                          "medium": "english", "talk_language": "tanglish"}
    r = c.post("/api/explain/simpler", headers=ORIGIN)
    assert r.json()["level"] == 2 and r.json()["level_name"] == "everyday"
    r = c.post("/api/explain/check", json={"answer": "theriyala"}, headers=ORIGIN)
    assert r.json()["understood"] is False and r.json()["level"] == 3


def test_stream_returns_server_sent_events(setup):
    c, *_ = setup
    c.post("/api/profiles", json=class9(), headers=ORIGIN)
    r = c.post("/api/explain", json={"question": "zorb?", "stream": True}, headers=ORIGIN)
    assert r.headers["content-type"].startswith("text/event-stream")
    types = [ln.split(": ", 1)[1] for ln in r.text.splitlines() if ln.startswith("event: ")]
    assert types[0] == "sentence" and types[-2:] == ["card", "final"]
    data = [json.loads(ln[6:]) for ln in r.text.splitlines() if ln.startswith("data: ")]
    assert data[-1]["explanation"]["level"] == 1
