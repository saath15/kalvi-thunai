"""With the Gemini gate open, nothing Sarvam is built or called: speech out, listening, text and
a talk on a book topic over the real socket. Every Sarvam constructor and call is made to fail loudly."""

from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

from app import provider
from app.book import llm
from app.config import load_settings
from app.main import create_app
from app.voice import stt, tts
from app.voice.gemini_stt import GeminiSTT
from app.voice.gemini_tts import GeminiTTS

from ..fake_gemini import FakeLive
from ..helpers import sign_up

ORIGIN = {"origin": "http://testserver"}


@pytest.fixture
def forbidden(monkeypatch):
    used: list[str] = []

    def forbid(name):
        def fail(*_a, **_kw):
            used.append(name)
            raise AssertionError(f"{name} used in Gemini mode")

        return fail

    monkeypatch.setattr(tts.SarvamTTS, "__init__", forbid("SarvamTTS"))
    monkeypatch.setattr(stt.RealtimeSTT, "__init__", forbid("RealtimeSTT"))
    monkeypatch.setattr(llm, "_call_sarvam", forbid("sarvam text"))
    monkeypatch.setattr(llm, "_stream_sarvam", forbid("sarvam stream"))
    return used


def test_a_gated_topic_talk_over_the_socket_never_touches_sarvam(forbidden, monkeypatch, tmp_path):
    fake = FakeLive()

    class Client:
        def __init__(self, api_key, **_kw):
            self.aio = NS(live=NS(connect=lambda model, config: fake.connect(api_key, model, config)))

    monkeypatch.setattr("google.genai.Client", Client)
    monkeypatch.setattr(llm, "_call_gemini", lambda *a, **kw: ('{"command": "none", "answer": false}', {}))
    monkeypatch.setattr(llm, "_stream_gemini", lambda *a, **kw: iter(["Sari. "]))
    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path / "llm")
    monkeypatch.setenv("KT_EVALUATION", "1")
    monkeypatch.delenv("KT_VOICE_PROVIDER", raising=False)
    app = create_app(load_settings({"GEMINI_API_KEY": "fake", "SARVAM_API_KEY": "fake",
                                    "DB_PATH": str(tmp_path / "state" / "app.db"),
                                    "LOG_DIR": str(tmp_path / "logs"), "DATA_DIR": "data"}))
    client = TestClient(app)
    assert client.post("/api/evaluation/adult", json={"confirm": True}, headers=ORIGIN).status_code == 200
    sign_up(client)
    heard = []
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "say", "phrase": "greeting"})
        ws.send_json({"type": "start", "mode": "talk", "topic": {"topic_id": "c8-1.2"}})
        for _ in range(60):
            message = ws.receive()
            if message.get("bytes"):
                heard.append("audio")
            if len(heard) >= 3:
                break
        ws.send_json({"type": "stop"})
    assert forbidden == []
    assert heard, "nothing was spoken"
    assert fake.connects, "the Gemini voice was never opened"


def test_the_session_builds_only_gemini_speech(forbidden, tmp_path):
    import contextvars

    from app.voice.session import VoiceSession

    async def nothing(_):
        pass

    def check():
        provider.use_gemini(True)
        s = load_settings({"DATA_DIR": str(tmp_path), "LOG_DIR": str(tmp_path / "logs"),
                           "GEMINI_API_KEY": "fake", "SARVAM_API_KEY": "fake"})
        session = VoiceSession(nothing, nothing, s)
        assert isinstance(session.tts, GeminiTTS) and isinstance(session._default_stt([]), GeminiSTT)
        assert [name for name, _m, _k in llm.providers("sarvam")] == ["gemini"] * len(llm.providers())

    contextvars.copy_context().run(check)
    assert forbidden == []
