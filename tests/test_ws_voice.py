"""The /ws voice loop end to end, keyless and against the local Sarvam protocol fake."""

import asyncio
import time
import json

from fastapi.testclient import TestClient

from app.config import load_settings
from app.main import create_app
from app.voice.never_silent import PauseFiller
from app.voice.session import VoiceSession
from app.voice.stt import CHUNK_BYTES

from .fake_sarvam import KEY

VOICED = b"\x10\x00" * (CHUNK_BYTES // 2)
SILENT = b"\x00" * CHUNK_BYTES


def recv_until(ws, kind, limit=200):
    """Read messages until one of `kind` arrives; return (that message, everything read)."""
    seen = []
    for _ in range(limit):
        msg = ws.receive()
        if msg.get("text") is not None:
            data = json.loads(msg["text"])
            seen.append(data)
            if data.get("type") == kind:
                return data, seen
        elif msg.get("bytes") is not None:
            seen.append(msg["bytes"])
    raise AssertionError(f"no {kind} in {seen[:20]}")


def keyed_client(fake, tmp_path):
    settings = load_settings({
        "SARVAM_API_KEY": KEY, "SARVAM_BASE_URL": fake.base_url,
        "DATA_DIR": str(tmp_path / "data"), "LOG_DIR": str(tmp_path / "logs"),
    })
    return TestClient(create_app(settings))


def log_events(tmp_path):
    path = tmp_path / "logs" / "sessions.jsonl"
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


# ---- keyless ---------------------------------------------------------------------------------
def test_keyless_hello_reports_voice_off(client):
    with client.websocket_connect("/ws") as ws:
        hello = ws.receive_json()
        assert hello["phase"] == "P2-voice"
        assert hello["voice"]["stt"] is False and hello["voice"]["tts"] is False
        assert hello["voice"]["phrases"] >= 10


def test_keyless_start_says_key_not_set(client):
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "start", "keyterms": ["photosynthesis"]})
        err = ws.receive_json()
        assert err == {"type": "error", "feature": "stt", "code": "key_not_set"}  # no internal detail
        ws.send_bytes(VOICED)  # audio is still accepted and counted
        ws.send_json({"type": "stop"})
        assert ws.receive_json() == {"type": "stats", "frames": 1, "bytes": CHUNK_BYTES}


def test_keyless_say_shows_the_caption_then_key_not_set(client):
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "say", "phrase": "flip"})
        err, seen = recv_until(ws, "error")
        caption = next(m for m in seen if isinstance(m, dict) and m["type"] == "caption")
        assert caption["kind"] == "app" and "டீச்சர்" in caption["text"]
        assert err["feature"] == "tts" and err["code"] == "key_not_set"


def test_unknown_phrase_is_an_error(client):
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "say", "phrase": "nope"})
        assert ws.receive_json()["code"] == "unknown_phrase"


# ---- with the protocol fake ------------------------------------------------------------------
def test_captions_flow_from_stt_to_the_browser(fake_sarvam, tmp_path):
    c = keyed_client(fake_sarvam, tmp_path)
    with c.websocket_connect("/ws") as ws:
        assert ws.receive_json()["voice"]["stt"] is True
        ws.send_json({"type": "start", "keyterms": ["photosynthesis", "chlorophyll"]})
        recv_until(ws, "stt.ready")
        ws.send_bytes(VOICED)
        partial, _ = recv_until(ws, "caption")
        assert partial["kind"] == "partial" and partial["text"] == "u0 p1"
        ws.send_json({"type": "vad", "event": "speech_end"})
        ws.send_bytes(SILENT)
        final = None
        while final is None:
            msg, _ = recv_until(ws, "caption")
            final = msg if msg["kind"] == "final" else None
        assert final["text"] == "u0 final" and final["transcript"] == "u0 final"
        ws.send_json({"type": "stop"})
        stats, _ = recv_until(ws, "stats")
        assert stats["frames"] == 2
    q = fake_sarvam.state.stt_queries[0]
    assert json.loads(q["keyterms"]) == ["photosynthesis", "chlorophyll"]
    finals = [e for e in log_events(tmp_path) if e["event"] == "stt_final"]
    assert finals and finals[0]["speech_end_to_final_ms"] is not None
    assert "u0" not in json.dumps(finals)  # timings only, no transcript text in the log


def test_say_streams_tts_audio_framed_by_start_and_end(fake_sarvam, tmp_path):
    c = keyed_client(fake_sarvam, tmp_path)
    with c.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "say", "phrase": "distress"})  # two sentences, two calls
        ends = []
        audio = 0
        while len(ends) < 2:
            end, seen = recv_until(ws, "tts.end")
            ends.append(end)
            audio += sum(len(m) for m in seen if isinstance(m, bytes))
        assert all(e["ok"] for e in ends)
        assert [e["seq"] for e in ends] == [0, 1]
        assert audio > 0 and ends[0]["first_audio_ms"] is not None
    assert len(fake_sarvam.state.tts_requests) == 2
    tts_logs = [e for e in log_events(tmp_path) if e["event"] == "tts"]
    assert len(tts_logs) == 2 and all(e["first_audio_ms"] is not None for e in tts_logs)


def test_barge_in_stops_the_stream(fake_sarvam, tmp_path):
    fake_sarvam.state.tts_delay_s = 0.25
    fake_sarvam.state.tts_chunks = 12
    c = keyed_client(fake_sarvam, tmp_path)
    with c.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "say", "phrase": "flip"})
        msg = ws.receive()
        while msg.get("bytes") is None:
            msg = ws.receive()
        ws.send_json({"type": "barge_in", "stop_ms": 12.5})
        stopped, seen = recv_until(ws, "tts.stopped")
        assert stopped["reason"] == "barge_in"
        assert not any(isinstance(m, dict) and m.get("type") == "tts.end" for m in seen)
    barge = [e for e in log_events(tmp_path) if e["event"] == "barge_in"]
    assert barge and barge[0]["client_stop_ms"] == 12.5 and barge[0]["server_was_streaming"]
    assert barge[0]["server_cancel_ms"] < 300


# ---- never silent ----------------------------------------------------------------------------
def _session(tmp_path, tick=0.02, clock=None):
    sent = []

    async def send_json(m):
        sent.append(m)

    async def send_bytes(b):
        sent.append(b)

    settings = load_settings({"DATA_DIR": str(tmp_path / "data"), "LOG_DIR": str(tmp_path / "logs")})
    extra = {"clock": clock} if clock is not None else {}
    return VoiceSession(send_json, send_bytes, settings, tick_s=tick, **extra), sent


def _app_captions(sent):
    return [m.get("phrase") for m in sent if isinstance(m, dict) and m.get("kind") == "app"]


class FakeClock:
    """A manually advanced clock: the never-silent rules are driven by it, so no test depends on
    how busy the machine is. Real time is only used as an upper bound while waiting."""

    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


async def _until(predicate, timeout=10.0):
    deadline = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < deadline, "the expected event never happened"
        await asyncio.sleep(0.005)


def test_think_plays_the_filler_within_one_second(tmp_path):
    async def run():
        clock = FakeClock()
        session, sent = _session(tmp_path, clock=clock)
        work = asyncio.get_running_loop().create_future()
        task = asyncio.create_task(session.think(work))
        await _until(lambda: sent and sent[0] == {"type": "orb", "state": "thinking"})
        clock.advance(0.9)  # the filler is due at 0.6 s and must land before 1 s
        await _until(lambda: _app_captions(sent) == ["thinking"])
        work.set_result("done")
        result = await task
        await session.close()
        return result, sent

    result, sent = asyncio.run(run())
    assert result == "done"
    assert sent[0] == {"type": "orb", "state": "thinking"}
    assert _app_captions(sent) == ["thinking"]
    think = [e for e in log_events(tmp_path) if e["event"] == "think"][0]
    assert think["first_filler_ms"] <= 1000 and think["fillers"] == 1


def test_think_repeats_the_filler_after_four_seconds(tmp_path):
    async def run():
        clock = FakeClock()
        session, sent = _session(tmp_path, clock=clock)
        work = asyncio.get_running_loop().create_future()
        task = asyncio.create_task(session.think(work))
        await _until(lambda: sent and sent[0] == {"type": "orb", "state": "thinking"})
        clock.advance(0.7)
        await _until(lambda: _app_captions(sent) == ["thinking"])
        clock.advance(3.4)  # 4.1 s in: the repeat is due at 4 s
        await _until(lambda: _app_captions(sent) == ["thinking", "thinking"])
        work.set_result(None)
        await task
        await session.close()
        return sent

    assert _app_captions(asyncio.run(run())) == ["thinking", "thinking"]


def test_fast_result_needs_no_filler(tmp_path):
    async def run():
        clock = FakeClock()  # the clock never moves, so the filler can never become due
        session, sent = _session(tmp_path, clock=clock)
        await session.think(asyncio.sleep(0.05))
        return sent

    assert _app_captions(asyncio.run(run())) == []


def test_teach_mode_pause_plays_a_filler(tmp_path):
    async def run():
        clock = FakeClock()
        session, sent = _session(tmp_path, clock=clock)
        session.set_mode("teach")
        session.pause = PauseFiller(pause_s=0.2, min_gap_s=5)
        session._ensure_ticker()
        session.client_vad("speech_start")
        session.client_vad("speech_end")
        clock.advance(0.3)  # a 0.3 s pause is longer than the 0.2 s rule
        await _until(lambda: _app_captions(sent) == ["filler_mm"])
        await session.close()
        return sent

    assert _app_captions(asyncio.run(run())) == ["filler_mm"]


# ---- profile context -------------------------------------------------------------------------
def test_start_carries_the_profile_even_without_a_key(client):
    with client.websocket_connect("/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "start", "profile": {"display_name": "  A  B ", "class": "8",
                                                   "medium": "Tamil", "talk_language": "tanglish"}})
        assert ws.receive_json()["code"] == "key_not_set"
        ws.send_json({"type": "profile", "profile": {"class": 8, "medium": "tamil"}})
        assert ws.receive_json() == {"type": "profile", "profile": {"class": 8, "medium": "tamil"}}


def test_profile_drops_unknown_and_bad_fields(tmp_path):
    session, _ = _session(tmp_path)
    clean = session.set_profile({"display_name": "x" * 99, "class": 12, "medium": "french",
                                 "talk_language": "English", "password": "nope"})
    assert clean == {"display_name": "x" * 40, "talk_language": "english"}
    assert session.set_profile("not a dict") == clean
    assert session.set_profile({"class": True}) == {}
