"""The live route list, and who may call each route.

A new route fails this file until someone adds it to PUBLIC or SIGNED_IN on purpose, so nothing
becomes reachable without a session by accident. PUBLIC routes must never spend money, except
spoken sign-up, which has its own limit and daily cap.
"""

import re

import pytest
from fastapi.routing import APIRoute, APIWebSocketRoute
from fastapi.testclient import TestClient

from app.book import llm
from app.config import load_settings
from app.main import create_app
from app.security.ratelimit import default_limiter

from ..helpers import ORIGIN, sign_up

# Reachable with no session at all.
PUBLIC = {
    "GET /", "GET /health", "GET /api/features",
    "GET /api/session", "GET /api/profiles", "GET /api/family", "GET /api/username-suggest",
    "POST /api/profiles", "POST /api/login", "POST /api/logout",
    "POST /api/onboarding/parse",  # the only paid public call: limited and capped
    "POST /api/admin/login", "POST /api/admin/logout",
    # evaluation prototype (404 unless KT_EVALUATION=1; no spend): the 18+ gate, the fictional
    # demo family (needs the 18+ cookie) and robots.txt
    "GET /api/evaluation", "POST /api/evaluation/adult", "POST /api/evaluation/demo-family",
    "POST /api/evaluation/demo-login", "GET /robots.txt",
}
# Need a student, parent or admin session; an anonymous caller gets 401 or 403.
SIGNED_IN = {
    "GET /api/me", "PATCH /api/me", "POST /api/me/credential",
    "GET /api/family/audit",
    "DELETE /api/profiles/{profile_id}",
    "GET /api/admin/status", "POST /api/admin/demo-mode", "GET /api/admin/me",
    "GET /api/admin/books", "POST /api/admin/reindex", "GET /api/admin/usage",
    "GET /api/topics", "GET /api/topics/find", "GET /api/topics/{topic_id}", "GET /api/search",
    "POST /api/doubt", "POST /api/voice/command",
    "POST /api/explain", "POST /api/explain/simpler", "POST /api/explain/check",
    "GET /api/reports/me", "GET /api/reports/me/summary-text", "GET /api/progress/me",
    "GET /api/family/reports", "GET /report/print",
    "GET /api/history", "GET /api/history/search", "GET /api/history/recall",
    "GET /api/history/{session_id}", "DELETE /api/history/{session_id}", "DELETE /api/history",
    "GET /api/family/history",
    "GET /api/todos", "POST /api/todos", "PATCH /api/todos/{todo_id}", "DELETE /api/todos/{todo_id}",
    "GET /api/coach", "GET /api/notes", "POST /api/notes", "DELETE /api/notes/{note_id}",
    "DELETE /api/notes", "GET /api/family/settings", "PATCH /api/family/settings",
    "GET /api/sessions", "POST /api/sessions/new", "GET /api/sessions/turns/{turn_id}/audio",
    "GET /api/sessions/{session_id}", "GET /api/sessions/{session_id}/turns",
    "PATCH /api/sessions/{session_id}", "DELETE /api/sessions/{session_id}",
    "POST /api/sessions/{session_id}/resume",
    "GET /api/exercises", "POST /api/exercises/check", "GET /api/quiz", "POST /api/quiz/answer", "GET /api/clips/{name}", "GET /api/progress/subjects", "GET /api/progress/charts",
    "GET /api/figures", "GET /api/figures/{book_id}/{file}", "GET /api/book/units",
}
# No session needed, but nothing happens without the parent PIN (rate-limited with lockouts).
PIN_GATED = {"POST /api/family/parent-pin", "POST /api/family/verify-pin", "POST /api/family/parent-login"}
SOCKETS = {"/ws"}  # has its own handshake checks


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("KT_NO_DOTENV", "1")
    default_limiter.reset()
    return create_app(load_settings({"DATA_DIR": str(tmp_path / "data"), "LOG_DIR": str(tmp_path / "logs"),
                                     "DB_PATH": str(tmp_path / "state" / "app.db")}))


def _routes(app):
    out = set()
    for route in app.routes:
        if isinstance(route, APIRoute):
            out |= {f"{m} {route.path}" for m in route.methods if m != "HEAD"}
    return out


def test_the_live_route_list_is_exactly_the_reviewed_one(app):
    live = _routes(app) - {"GET /{path:path}"}
    unknown = live - PUBLIC - SIGNED_IN - PIN_GATED
    assert not unknown, f"new routes must be added to PUBLIC or SIGNED_IN on purpose: {sorted(unknown)}"
    missing = (PUBLIC | SIGNED_IN | PIN_GATED) - live - {"GET /"}
    assert not missing, f"listed but not served: {sorted(missing)}"
    assert not PUBLIC & SIGNED_IN
    assert {r.path for r in app.routes if isinstance(r, APIWebSocketRoute)} == SOCKETS


@pytest.mark.parametrize("entry", sorted(SIGNED_IN))
def test_every_protected_route_refuses_an_anonymous_caller(app, entry):
    method, path = entry.split(" ", 1)
    path = re.sub(r"\{[^}]+\}", "1", path)
    client = TestClient(app)
    kwargs = {"headers": ORIGIN}
    if method in ("POST", "PATCH", "DELETE"):
        kwargs["json"] = {"question": "x", "answer": "x", "transcript": "x", "pin": "1234", "confirm": True}
    elif "find" in path or "search" in path:
        kwargs["params"] = {"q": "water"}
    res = client.request(method, path, **kwargs)
    assert res.status_code in (401, 403), f"{entry} answered {res.status_code}: {res.text[:200]}"


def test_pin_gated_routes_do_nothing_without_the_right_pin(app):
    client = TestClient(app)
    fresh = client.post("/api/family/parent-pin", json={"pin": "2468"}, headers=ORIGIN)
    assert fresh.status_code == 403 and fresh.json()["error"] == "sign_up_first"
    sign_up(client, parent_pin="9051")
    client.cookies.clear()
    assert client.post("/api/family/verify-pin", json={"pin": "0000"}, headers=ORIGIN).status_code == 403
    assert client.post("/api/family/parent-pin", json={"pin": "1357"}, headers=ORIGIN).status_code == 409
    res = client.post("/api/family/parent-pin", json={"pin": "1357", "current_pin": "0000"}, headers=ORIGIN)
    assert res.status_code == 403
    assert "kt_parent" not in client.cookies


def test_old_open_book_routes_are_gone(app):
    client = TestClient(app)
    for method, path in (("GET", "/topics"), ("GET", "/search?q=water"), ("POST", "/doubt")):
        res = client.request(method, path, json={"question": "x"} if method == "POST" else None)
        assert res.status_code in (404, 405), f"{method} {path} answered {res.status_code}"


def test_anonymous_callers_cannot_spend_money_on_doubts(app, monkeypatch):
    calls = []
    monkeypatch.setattr(llm, "complete", lambda *a, **k: calls.append(1))
    monkeypatch.setattr(llm, "stream", lambda *a, **k: calls.append(1) or iter(()))
    client = TestClient(app)
    for _ in range(5):
        assert client.post("/api/doubt", json={"question": "why is the sky blue"}, headers=ORIGIN).status_code == 401
        assert client.post("/api/explain", json={"question": "why"}, headers=ORIGIN).status_code == 401
        assert client.post("/api/voice/command", json={"transcript": "hi"}, headers=ORIGIN).status_code == 401
        assert client.post("/api/exercises/check", json={"unit_no": 1, "part_no": 1, "q_no": 1, "answer": "a"},
                           headers=ORIGIN).status_code == 401
    assert calls == []


def test_cross_site_posts_are_refused_even_with_a_session(app):
    client = sign_up(TestClient(app))
    for path, body in (("/api/doubt", {"question": "x"}), ("/api/explain", {"question": "x"}),
                       ("/api/voice/command", {"transcript": "x"})):
        res = client.post(path, json=body, headers={"Origin": "https://evil.example"})
        assert res.status_code == 403, f"{path}: {res.status_code}"
        assert res.json()["error"] == "bad_origin"


def test_a_student_only_sees_their_class_and_lower(app):
    client = sign_up(TestClient(app), klass=8)
    assert client.get("/api/topics").status_code == 200
    assert client.get("/api/topics", params={"class": 6}).status_code == 200
    for path, params in (("/api/topics", {"class": 9}), ("/api/search", {"q": "water", "class": 10}),
                         ("/api/topics/find", {"q": "water", "class": 9})):
        res = client.get(path, params=params)
        assert res.status_code == 403 and res.json()["error"] == "class_not_allowed", path
    assert client.get("/api/search", params={"q": "water", "k": 20}).status_code == 422  # at most 5


def test_daily_cap_stops_paid_calls_and_says_so(app):
    object.__setattr__(app.state.settings, "daily_ai_calls", 2)
    client = sign_up(TestClient(app))
    codes = [client.post("/api/voice/command", json={"transcript": "hello"}, headers=ORIGIN).status_code
             for _ in range(2)]
    assert codes == [200, 200]
    res = client.post("/api/voice/command", json={"transcript": "hello"}, headers=ORIGIN)
    assert res.status_code == 429 and res.json()["error"] == "daily_limit"
    # the cap is shared by every paid route, so switching routes does not help
    assert client.post("/api/doubt", json={"question": "water"}, headers=ORIGIN).status_code == 429


def test_per_minute_limit_returns_retry_after(app):
    client = sign_up(TestClient(app))
    codes = [client.get("/api/search", params={"q": "water"}).status_code for _ in range(21)]
    assert codes[-1] == 429 and 429 not in codes[:20]
    res = client.get("/api/search", params={"q": "water"})
    assert int(res.headers["retry-after"]) >= 1 and res.json()["retry_after"] >= 1


def test_spoken_sign_up_is_limited_even_without_a_session(app):
    client = TestClient(app)
    body = {"step": "name", "transcript": "en peru Kavya"}
    codes = [client.post("/api/onboarding/parse", json=body, headers=ORIGIN).status_code for _ in range(14)]
    assert codes[:12] == [503] * 12  # no key in tests: allowed through, nothing spent
    assert codes[12:] == [429, 429]


def test_spoken_sign_up_has_a_shared_daily_cap(app):
    object.__setattr__(app.state.settings, "daily_anon_ai_calls", 1)
    client = TestClient(app)
    body = {"step": "name", "transcript": "en peru Kavya"}
    assert client.post("/api/onboarding/parse", json=body, headers=ORIGIN).status_code == 503
    res = client.post("/api/onboarding/parse", json=body, headers=ORIGIN)
    assert res.status_code == 429 and res.json()["error"] == "daily_limit"
