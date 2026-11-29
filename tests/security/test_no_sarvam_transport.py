"""With the Gemini gate open, no request or socket reaches a Sarvam host, whatever builds it:
every httpx request and every websocket connect to a Sarvam address fails the test. Covers
talk (Gemini Live, and the backup voice when Live will not open) and a lesson."""

from types import SimpleNamespace as NS

import httpx
import pytest
from fastapi.testclient import TestClient

from app.book import llm
from app.config import load_settings
from app.main import create_app
from app.voice import gemini_live, stt

from ..fake_gemini import FakeLive
from ..helpers import sign_up

ORIGIN = {"origin": "http://testserver"}
PCM = b"\x00\x00" * 1600


@pytest.fixture
def no_sarvam_wire(monkeypatch):
    hits: list[str] = []

    def check(url) -> None:
        if "sarvam" in str(url).lower():
            hits.append(str(url))
            # a normal network failure, so the app carries on and the test ends with the hit listed
            raise httpx.ConnectError(f"Sarvam reached in Gemini mode: {url}")

    real_send, real_async_send = httpx.Client.send, httpx.AsyncClient.send

    def send(self, request, *a, **kw):
        check(request.url)
        return real_send(self, request, *a, **kw)

    async def async_send(self, request, *a, **kw):
        check(request.url)
        return await real_async_send(self, request, *a, **kw)

    async def ws_connect(url, *a, **kw):
        check(url)
        raise OSError(f"unexpected websocket {url}")

    monkeypatch.setattr(httpx.Client, "send", send)
    monkeypatch.setattr(httpx.AsyncClient, "send", async_send)
    monkeypatch.setattr(stt, "_default_connect", ws_connect)
    import websockets.asyncio.client as wsc

    monkeypatch.setattr(wsc, "connect", lambda url, *a, **kw: check(url) or (_ for _ in ()).throw(
        OSError(f"unexpected websocket {url}")))
    return hits


@pytest.fixture
def gated_app(monkeypatch, tmp_path):
    fake = FakeLive()

    class Client:
        def __init__(self, api_key, **_kw):
            self.aio = NS(live=NS(connect=lambda model, config: fake.connect(api_key, model, config)))

    monkeypatch.setattr("google.genai.Client", Client)
    monkeypatch.setattr(llm, "_call_gemini", lambda *a, **kw: ('{"command": "none", "answer": false}', {}))
    monkeypatch.setattr(llm, "_stream_gemini", lambda *a, **kw: iter(["Sari, sollu. "]))
    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path / "llm")
    monkeypatch.setattr(llm, "_serve_cap", None)
    monkeypatch.setenv("KT_EVALUATION", "1")
    monkeypatch.delenv("KT_VOICE_PROVIDER", raising=False)
    app = create_app(load_settings({"GEMINI_API_KEY": "fake", "SARVAM_API_KEY": "fake",
                                    "DB_PATH": str(tmp_path / "state" / "app.db"),
                                    "LOG_DIR": str(tmp_path / "logs"), "DATA_DIR": "data"}))
    llm.set_serve_cap(None)
    client = TestClient(app)
    assert client.post("/api/evaluation/adult", json={"confirm": True}, headers=ORIGIN).status_code == 200
    sign_up(client)
    return client, fake


def spoken(ws, hits: list, want: int = 2, limit: int = 80) -> int:
    got = 0
    for _ in range(limit):
        if hits:
            return got
        message = ws.receive()
        if message.get("bytes"):
            got += 1
            if got >= want:
                break
    return got


def test_talk_on_gemini_live_never_reaches_sarvam(no_sarvam_wire, gated_app):
    client, fake = gated_app
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "start", "mode": "talk"})
        for _ in range(5):
            ws.send_bytes(PCM)
        assert spoken(ws, no_sarvam_wire) >= 1 or no_sarvam_wire
        ws.send_json({"type": "stop"})
    assert no_sarvam_wire == [] and fake.connects


def test_the_backup_talk_voice_stays_on_gemini(no_sarvam_wire, gated_app, monkeypatch):
    client, fake = gated_app

    async def no_live(self):
        return False

    monkeypatch.setattr(gemini_live.GeminiVoice, "start", no_live)
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "start", "mode": "talk"})  # Live will not open: Talk with Gemini text
        for _ in range(5):
            ws.send_bytes(PCM)
        assert spoken(ws, no_sarvam_wire) >= 1 or no_sarvam_wire
        ws.send_json({"type": "stop"})
    assert no_sarvam_wire == []
    models = {m for m, _c in fake.connects}
    assert models & {"gemini-3.8-live", "gemini-3.5-transcribe-live"}  # reading and listening voices


def test_a_lesson_never_reaches_sarvam(no_sarvam_wire, gated_app):
    client, fake = gated_app
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "say", "phrase": "greeting"})
        ws.send_json({"type": "lesson.start", "topic_id": "c8-1.2"})
        assert spoken(ws, no_sarvam_wire, 3) >= 3 or no_sarvam_wire
        ws.send_bytes(PCM)
        ws.send_json({"type": "stop"})
    assert no_sarvam_wire == [] and fake.connects
