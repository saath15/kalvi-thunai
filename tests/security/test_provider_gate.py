"""Who may reach Gemini: adult evaluators behind the 18+ gate on the hosted prototype, or the
owner on this computer. Nobody else, and the decision covers the text client too."""

import pytest
from fastapi.testclient import TestClient

from app import provider
from app.book import llm
from app.config import load_settings
from app.main import create_app

ORIGIN = {"origin": "http://testserver"}
FAR = {"host": "kalvi.example.org", "x-forwarded-for": "203.0.113.9"}
LOCAL = {"host": "localhost:8000"}


@pytest.fixture
def clean(monkeypatch):
    for name in ("KT_GEMINI_ADULT_TEST", "KT_EVALUATION", "KT_VOICE_PROVIDER"):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def settings(tmp_path, key=True):
    env = {"DB_PATH": str(tmp_path / "state" / "app.db"), "LOG_DIR": str(tmp_path / "logs")}
    return load_settings({**env, **({"GEMINI_API_KEY": "fake"} if key else {})})


def confirmed_cookie(app) -> dict:
    client = TestClient(app)
    assert client.post("/api/evaluation/adult", json={"confirm": True}, headers=ORIGIN).status_code == 200
    return {"kt_adult": client.cookies.get("kt_adult")}


def test_nobody_by_default(clean, tmp_path):
    s = settings(tmp_path)
    assert provider.gemini_allowed(LOCAL, "127.0.0.1", {}, s) is False
    assert provider.gemini_allowed(FAR, "203.0.113.9", {"kt_adult": "made-up"}, s) is False


def test_the_hosted_prototype_needs_the_adult_confirmation(clean, tmp_path):
    clean.setenv("KT_EVALUATION", "1")
    s = settings(tmp_path)
    cookie = confirmed_cookie(create_app(s))
    assert provider.gemini_allowed(FAR, "10.0.0.2", cookie, s) is True
    assert provider.gemini_allowed(FAR, "10.0.0.2", {}, s) is False
    assert provider.gemini_allowed(FAR, "10.0.0.2", {"kt_adult": "made-up"}, s) is False
    assert provider.gemini_allowed(FAR, "10.0.0.2", cookie, settings(tmp_path, key=False)) is False
    clean.setenv("KT_VOICE_PROVIDER", "sarvam")
    assert provider.gemini_allowed(FAR, "10.0.0.2", cookie, s) is False
    clean.delenv("KT_VOICE_PROVIDER")
    clean.delenv("KT_EVALUATION")  # the same cookie means nothing outside the evaluation build
    assert provider.gemini_allowed(FAR, "10.0.0.2", cookie, s) is False


@pytest.mark.parametrize("headers,ip,expected", [
    (LOCAL, "127.0.0.1", True), ({"host": "127.0.0.1:8000"}, "::1", True),
    (LOCAL, "100.88.1.4", False), (LOCAL, "192.168.1.20", False),
    ({"host": "box.tail1234.ts.net"}, "127.0.0.1", False),
    ({**LOCAL, "x-forwarded-for": "203.0.113.9"}, "127.0.0.1", False),
    ({**LOCAL, "tailscale-user-login": "someone"}, "127.0.0.1", False), ({}, "127.0.0.1", False),
])
def test_the_local_switch_is_for_this_computer_only(clean, tmp_path, headers, ip, expected):
    clean.setenv("KT_GEMINI_ADULT_TEST", "1")
    assert provider.gemini_allowed(headers, ip, {}, settings(tmp_path)) is expected


def test_the_text_client_follows_the_request(clean, tmp_path):
    clean.setenv("KT_EVALUATION", "1")
    clean.setenv("GEMINI_API_KEY", "fake")
    clean.setenv("SARVAM_API_KEY", "fake")
    app = create_app(settings(tmp_path))
    seen = []

    @app.get("/api/test-provider")
    def which() -> dict:
        seen.append({name for name, _m, _k in llm.providers()})
        return {}

    # the SPA catch-all was added first, so move the test route in front of it
    app.router.routes.insert(0, app.router.routes.pop())
    stranger = TestClient(app)
    stranger.get("/api/test-provider")
    evaluator = TestClient(app, cookies=confirmed_cookie(app))
    evaluator.get("/api/test-provider")
    stranger.get("/api/test-provider")  # the evaluator's choice does not stick to the next request
    assert seen == [{"sarvam"}, {"gemini"}, {"sarvam"}]
    assert provider.gemini_active() is False


def test_the_screen_flags_follow_the_provider_in_use(clean, tmp_path):
    """The hosted evaluation build has only a Gemini key: not demo mode, keys present."""
    clean.setenv("KT_EVALUATION", "1")
    clean.setenv("KT_VOICE_PROVIDER", "gemini")
    got = TestClient(create_app(settings(tmp_path))).get("/api/features").json()
    assert got["demo_mode"] is False and got["keys"] == {"voice": True, "ai": True}
    assert provider.deployment_provider(settings(tmp_path, key=False)) == "sarvam"
    bare = TestClient(create_app(settings(tmp_path, key=False))).get("/api/features").json()
    assert bare["demo_mode"] is True and bare["keys"] == {"voice": False, "ai": False}


def test_outside_the_evaluation_build_a_gemini_key_alone_opens_nothing(clean, tmp_path):
    got = TestClient(create_app(settings(tmp_path))).get("/api/features").json()
    assert got["demo_mode"] is True and got["keys"] == {"voice": False, "ai": False}
