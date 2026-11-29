"""The voice socket as a real server runs it (no KT_WS_ALLOW_ANON)."""

import json

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.config import load_settings
from app.main import create_app
from app.security import wsguard

from ..helpers import ORIGIN, sign_up


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.delenv("KT_WS_ALLOW_ANON", raising=False)
    monkeypatch.delenv("AUTH_ALLOWED_ORIGINS", raising=False)
    return create_app(load_settings({"DATA_DIR": str(tmp_path / "data"), "LOG_DIR": str(tmp_path / "logs"),
                                     "DB_PATH": str(tmp_path / "state" / "app.db")}))


def hello(ws):
    msg = ws.receive_json()
    assert msg["type"] == "hello"
    return msg


def closed_with(ws) -> int:
    with pytest.raises(WebSocketDisconnect) as stop:
        for _ in range(50):
            ws.receive_json()
    return stop.value.code


def test_another_site_cannot_open_the_socket(app):
    client = sign_up(TestClient(app))
    with pytest.raises(WebSocketDisconnect) as refused:
        with client.websocket_connect("/ws", headers={"origin": "https://evil.example"}):
            pass
    assert refused.value.code == wsguard.BAD_ORIGIN
    with client.websocket_connect("/ws", headers=ORIGIN and {"origin": "http://testserver"}) as ws:
        hello(ws)


def test_without_sign_in_only_the_sign_up_messages_work(app):
    with TestClient(app).websocket_connect("/ws") as ws:
        hello(ws)
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}
        for message in ({"type": "say", "phrase": "greeting"}, {"type": "lesson.start", "topic": "x"},
                        {"type": "start", "mode": "teach"}, {"type": "mystery"}):
            ws.send_json(message)
            assert ws.receive_json() == {"type": "error", "code": "sign_in_required"}, message


def test_anonymous_sockets_are_limited_per_address(app):
    client = TestClient(app)
    for _ in range(wsguard.ANON_PER_ADDRESS_PER_10_MIN):
        with client.websocket_connect("/ws") as ws:
            hello(ws)
    with pytest.raises(WebSocketDisconnect) as refused:
        with client.websocket_connect("/ws"):
            pass
    assert refused.value.code == wsguard.TOO_FAST


def test_a_student_has_one_socket_and_the_newer_one_wins(app):
    client = sign_up(TestClient(app))
    with client.websocket_connect("/ws") as first:
        hello(first)
        with client.websocket_connect("/ws") as second:
            hello(second)
            assert first.receive_json() == {"type": "error", "code": "replaced", "fatal": True}
            assert closed_with(first) == wsguard.REPLACED
            second.send_json({"type": "ping"})
            assert second.receive_json() == {"type": "pong"}


def test_logging_out_ends_the_socket(app):
    client = sign_up(TestClient(app))
    with client.websocket_connect("/ws") as ws:
        hello(ws)
        assert client.post("/api/logout", json={}, headers=ORIGIN).status_code == 200
        ws.send_json({"type": "say", "phrase": "greeting"})
        assert ws.receive_json()["code"] == "sign_in_required"
        assert closed_with(ws) == wsguard.NOT_SIGNED_IN


@pytest.mark.parametrize("frame", [b"\x00" * (wsguard.MAX_BINARY + 2),
                                   json.dumps({"type": "ping", "pad": "x" * wsguard.MAX_TEXT})],
                         ids=["audio", "text"])  # short ids: Windows limits environment variables
def test_oversized_frames_close_the_socket(app, frame):
    with sign_up(TestClient(app)).websocket_connect("/ws") as ws:
        hello(ws)
        ws.send_bytes(frame) if isinstance(frame, bytes) else ws.send_text(frame)
        assert closed_with(ws) == wsguard.TOO_BIG


def test_audio_faster_than_speech_closes_the_socket(app):
    with sign_up(TestClient(app)).websocket_connect("/ws") as ws:
        hello(ws)
        for _ in range(20):  # 20 x 2 seconds of audio at once, past the 12 second burst
            ws.send_bytes(b"\x00" * 64000)
        assert closed_with(ws) == wsguard.TOO_FAST


class Clock:
    t = 0.0

    def __call__(self):
        return self.t


def test_session_and_idle_limits():
    clock = Clock()
    student = type("S", (), {"id": 1})()
    guard = wsguard.SocketGuard(None, student, "t", "a", clock=clock)
    assert guard.time_left() == (wsguard.HEARTBEAT_S, wsguard.HEARTBEAT_LOST)
    clock.t = wsguard.IDLE_S - 5  # nothing but silence since the start
    assert guard.time_left() == (5, wsguard.IDLE)
    beat = {"text": '{"type":"ping"}'}
    assert guard.check(beat) is None
    clock.t = wsguard.IDLE_S + 1  # heartbeats alone do not count as activity
    assert guard.check(beat) == wsguard.IDLE
    assert guard.check({"text": '{"type":"mode"}'}) is None  # real activity starts the idle count again
    assert guard.check(beat) is None
    clock.t = wsguard.SESSION_S - 10
    guard.active_at = clock.t
    assert guard.time_left() == (10, wsguard.SESSION_OVER)
    clock.t = wsguard.SESSION_S + 1
    assert guard.check({"text": "{}"}) == wsguard.SESSION_OVER


def test_daily_speech_allowance_per_student(app):
    object.__setattr__(app.state.settings, "daily_stt_seconds", 10)
    student = type("S", (), {"id": 7})()
    guard = wsguard.SocketGuard(app.state.settings, student, "t", "a")
    five_seconds = wsguard.STT_CHARGE_S * wsguard.PCM_BYTES_PER_S
    assert guard.charge_speech(five_seconds - 1) is True  # not a full step yet
    assert guard.charge_speech(1) is True
    assert guard.charge_speech(five_seconds) is True
    assert guard.charge_speech(five_seconds) is False  # the 10 second allowance is used up
    other = wsguard.SocketGuard(app.state.settings, type("S", (), {"id": 8})(), "t", "a")
    assert other.charge_speech(five_seconds) is True


def test_a_silent_page_is_closed_and_the_reason_logged(app, monkeypatch):
    monkeypatch.setattr(wsguard, "HEARTBEAT_S", 0.3)
    with sign_up(TestClient(app)).websocket_connect("/ws") as ws:
        hello(ws)
        assert ws.receive_json() == {"type": "error", "code": "heartbeat_lost", "fatal": True}
        assert closed_with(ws) == wsguard.HEARTBEAT_LOST
    log = (app.state.settings.log_dir / "sessions.jsonl").read_text(encoding="utf-8")
    assert '"session_closed"' in log and '"heartbeat_lost"' in log


def test_closing_the_session_cancels_the_speech_being_streamed(tmp_path):
    import asyncio

    from app.voice.session import VoiceSession

    async def run():
        sent = []

        async def send(m):
            sent.append(m)

        class SlowVoice:
            sample_rate, available = 24000, True

            def is_cached(self, text):
                return False

            async def stream(self, sentence, allow_latin=False, language=None):
                while True:  # a line that would never end on its own
                    await asyncio.sleep(0.01)
                    yield bytes(480)

            async def aclose(self):
                pass

        session = VoiceSession(send, send, load_settings({"DATA_DIR": str(tmp_path), "LOG_DIR": str(tmp_path)}))
        session.tts = SlowVoice()
        await session.speak("வணக்கம்")
        await asyncio.sleep(0.1)
        task = session._speak_task
        await session.close()
        count = len(sent)
        await asyncio.sleep(0.1)
        return task, count, len(sent)

    task, at_close, later = asyncio.run(run())
    assert task.done() and task.cancelled()
    assert later == at_close  # not one more byte after the page left


def test_two_lines_back_to_back_stop_the_first(tmp_path):
    """Server side of the overlap fix: a filler is never started while a line is being heard."""
    import asyncio

    from app.voice.session import VoiceSession

    async def run():
        sent = []

        async def send_json(m):
            sent.append(m)

        async def send_bytes(b):
            sent.append(b)

        now = [100.0]
        session = VoiceSession(send_json, send_bytes,
                               load_settings({"DATA_DIR": str(tmp_path), "LOG_DIR": str(tmp_path)}),
                               tick_s=0.01, clock=lambda: now[0])
        session.speaking_id = "s1"
        session.lines["s1"] = {"started": now[0], "audio_ms": 3000, "chars": 10, "failed": False}
        session.set_mode("teach")
        session.pause.speech_started(now[0])
        session.pause.speech_ended(now[0])
        session._ensure_ticker()
        now[0] += 2.5  # a pause long enough for "mm", but the 3 second line is still playing
        await asyncio.sleep(0.1)
        during = [m for m in sent if isinstance(m, dict) and m.get("kind") == "app"]
        now[0] += 2.0  # the line has finished
        await asyncio.sleep(0.1)
        after = [m for m in sent if isinstance(m, dict) and m.get("kind") == "app"]
        await session.close()
        return during, after

    during, after = asyncio.run(run())
    assert during == []
    assert [m["phrase"] for m in after] == ["filler_mm"]
