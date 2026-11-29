"""Evaluation prototype (KT_EVALUATION=1): 18+ gate, fictional demo family, banner text, noindex."""

import json

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import db as dbmod
from app.config import load_settings
from app.main import create_app
from app.security.ratelimit import default_limiter

from ..helpers import ORIGIN

SIGNUP = {"display_name": "Test Adult", "class": 8, "school": "Test School", "board": "TN_STATE_BOARD",
          "medium": "english", "talk_language": "tanglish", "avatar": "leaf", "username": "testadult",
          "credential_type": "password", "secret": "test-secret-123", "parent_pin": "9051",
          "parent_consent": True}


def make(tmp_path, monkeypatch, on: bool, dist=None):
    monkeypatch.setenv("KT_NO_DOTENV", "1")
    if on:
        monkeypatch.setenv("KT_EVALUATION", "1")
        monkeypatch.setenv("KT_DEMO_FAMILIES", "1")
    else:
        monkeypatch.delenv("KT_EVALUATION", raising=False)
    default_limiter.reset()
    settings = load_settings({"DATA_DIR": str(tmp_path / "data"), "LOG_DIR": str(tmp_path / "logs"),
                              "DB_PATH": str(tmp_path / "state" / "app.db")})
    return create_app(settings, frontend_dist=dist)


@pytest.fixture
def on(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    topics = []
    for klass, n in ((9, 3), (6, 2)):
        for i in range(n):
            tid = f"c{klass}-{i}"
            topics.append({"id": tid, "title_en": f"Title {tid}", "title_ta": "தலைப்பு", "class": klass,
                           "medium": "en", "chapter": 1, "page": 10 + i,
                           "prerequisites": [f"c{klass}-0"] if i else [],
                           "key_ideas": [{"id": f"{tid}-i{k}", "en": f"Idea {k}", "ta": "கருத்து",
                                          "probe_ta": "?", "terms": ["x"], "page": 10 + i} for k in range(4)]})
    (data / "topics.json").write_text(json.dumps({"topics": topics}), encoding="utf-8")
    return make(tmp_path, monkeypatch, True)


def adult(client):
    res = client.post("/api/evaluation/adult", json={"confirm": True}, headers=ORIGIN)
    assert res.status_code == 200, res.text
    return client


def test_off_by_default_changes_nothing(tmp_path, monkeypatch):
    app = make(tmp_path, monkeypatch, False)
    c = TestClient(app)
    assert c.get("/api/evaluation").json() == {"enabled": False}
    assert c.post("/api/evaluation/adult", json={"confirm": True}, headers=ORIGIN).status_code == 404
    assert c.post("/api/evaluation/demo-family", headers=ORIGIN).status_code == 404
    assert c.get("/robots.txt").status_code == 404
    res = c.post("/api/profiles", json=SIGNUP, headers=ORIGIN)
    assert res.status_code == 201 and "x-robots-tag" not in res.headers


def test_sign_up_spoken_sign_up_and_socket_need_the_adult_confirmation(on):
    c = TestClient(on)
    res = c.post("/api/profiles", json=SIGNUP, headers=ORIGIN)
    assert res.status_code == 403 and res.json()["error"] == "adult_confirmation_required"
    res = c.post("/api/onboarding/parse", json={"step": "name", "transcript": "x"}, headers=ORIGIN)
    assert res.status_code == 403 and res.json()["error"] == "adult_confirmation_required"
    with pytest.raises(WebSocketDisconnect) as closed:
        with c.websocket_connect("/ws", headers=ORIGIN) as ws:
            ws.receive_json()
    assert closed.value.code == 4403
    assert c.post("/api/evaluation/adult", json={"confirm": False}, headers=ORIGIN).status_code == 422
    adult(c)
    assert c.post("/api/profiles", json=SIGNUP, headers=ORIGIN).status_code == 201
    with c.websocket_connect("/ws", headers=ORIGIN) as ws:
        assert ws.receive_json()["type"] == "hello"


def test_only_the_confirmation_is_stored(on):
    c = TestClient(on)
    res = c.post("/api/evaluation/adult", json={"confirm": True}, headers=ORIGIN)
    cookie = [h for h in res.headers.get_list("set-cookie") if h.startswith("kt_adult=")][0]
    assert "HttpOnly" in cookie
    assert c.get("/api/evaluation").json()["adult_confirmed"] is True
    conn = dbmod.connect(on.state.settings.db_file)
    try:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(adult_confirmations)")]
        assert cols == ["token_hash", "confirmed_at"]
        assert conn.execute("SELECT COUNT(*) FROM adult_confirmations").fetchone()[0] == 1
    finally:
        conn.close()


def test_demo_family_is_fictional_labelled_and_per_browser(on):
    a = adult(TestClient(on))
    assert TestClient(on).post("/api/evaluation/demo-family", headers=ORIGIN).status_code == 403  # no 18+
    res = a.post("/api/evaluation/demo-family", headers=ORIGIN)
    assert res.status_code == 201, res.text
    body = res.json()
    assert [(p["display_name"], p["class"], p["sample"]) for p in body["profiles"]] == \
        [("Kavya", 9, True), ("Arun", 6, True)]
    assert len(body["parent_pin"]) == 4 and body["sample_data"] is True
    picker = a.get("/api/profiles").json()["profiles"]
    assert [p["display_name"] for p in picker] == ["Kavya", "Arun"] and all(p["sample"] for p in picker)
    kavya = picker[0]["id"]
    me = a.post("/api/evaluation/demo-login", json={"profile_id": kavya}, headers=ORIGIN).json()
    assert me["display_name"] == "Kavya" and me["sample"] is True
    rep = a.get("/api/reports/me?period=week").json()
    assert rep["profile"]["sample"] is True and rep["sessions"] >= 3 and rep["minutes"] > 0
    assert rep["topics_taught"][0]["title_en"].startswith("Title c9-")
    hist = a.get("/api/history").json()["sessions"]
    assert hist and all(s["summary"].startswith("Sample data") for s in hist)
    # another browser gets its own copy and cannot sign into this one's students
    b = adult(TestClient(on))
    assert b.post("/api/evaluation/demo-login", json={"profile_id": kavya}, headers=ORIGIN).status_code == 404
    other = b.post("/api/evaluation/demo-family", headers=ORIGIN).json()["profiles"]
    assert {p["id"] for p in other}.isdisjoint({p["id"] for p in picker})
    # a real (non-sample) student is never one-tap
    a.post("/api/logout", headers=ORIGIN)
    sign = dict(SIGNUP, parent_pin=body["parent_pin"], username="realtest")
    real = a.post("/api/profiles", json=sign, headers=ORIGIN).json()
    assert a.post("/api/evaluation/demo-login", json={"profile_id": real["id"]}, headers=ORIGIN).status_code == 404


def test_noindex_everywhere(tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<!doctype html><html><head><title>x</title></head><body></body></html>",
                                     encoding="utf-8")
    app = make(tmp_path, monkeypatch, True, dist=dist)
    c = TestClient(app)
    page = c.get("/")
    assert '<meta name="robots" content="noindex, nofollow, noarchive">' in page.text
    assert page.headers["x-robots-tag"] == "noindex, nofollow, noarchive"
    assert c.get("/api/evaluation").headers["x-robots-tag"].startswith("noindex")
    robots = c.get("/robots.txt")
    assert robots.status_code == 200 and robots.text == "User-agent: *\nDisallow: /\n"


def test_status_carries_the_gate_and_banner_text(on):
    body = TestClient(on).get("/api/evaluation").json()
    assert body["enabled"] is True and body["adult_confirmed"] is False
    assert body["gate"].startswith("Kalvi Thunai prototype for the India Runs on Voice hackathon")
    assert "18+" in body["gate"] and "Not for use by children yet." in body["gate"]
    assert body["banner"].startswith("Prototype for adult evaluation.")
