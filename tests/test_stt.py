"""Sarvam realtime STT client against the local protocol fake."""

import asyncio
import json
from urllib.parse import parse_qs, urlsplit

import pytest

from app.voice.stt import CHUNK_BYTES, RealtimeSTT, build_url, clean_keyterms

from .fake_sarvam import KEY

VOICED = b"\x10\x00" * (CHUNK_BYTES // 2)
SILENT = b"\x00" * CHUNK_BYTES


def test_url_has_the_documented_query():
    url = build_url("https://api.sarvam.ai", model="saaras:v4", mode="codemix",
                    language_code="ta-IN", keyterms=["chlorophyll", "photosynthesis"])
    parts = urlsplit(url)
    assert parts.scheme == "wss"
    assert parts.netloc == "api.sarvam.ai"
    assert parts.path == "/speech-to-text-realtime/ws"
    q = {k: v[0] for k, v in parse_qs(parts.query).items()}
    assert q["model"] == "saaras:v4"
    assert q["mode"] == "codemix"
    assert q["language_code"] == "ta-IN"
    assert q["encoding"] == "linear16"
    assert q["sample_rate"] == "16000"
    assert json.loads(q["keyterms"]) == ["chlorophyll", "photosynthesis"]


def test_http_base_becomes_ws_and_no_keyterms_means_no_param():
    url = build_url("http://127.0.0.1:9", model="m", mode="codemix", language_code="ta-IN")
    assert url.startswith("ws://127.0.0.1:9/speech-to-text-realtime/ws?")
    assert "keyterms" not in url


def test_keyterms_are_capped_at_50_of_64_chars():
    terms = [f"term{i}" for i in range(80)] + ["x" * 100]
    cleaned = clean_keyterms(["  a  b ", "A  B", ""] + terms)
    assert cleaned[0] == "a b"
    assert len(cleaned) == 50
    assert all(len(t) <= 64 for t in clean_keyterms(["y" * 100]))


def test_missing_key_refuses_to_build():
    with pytest.raises(ValueError, match="key not set"):
        RealtimeSTT("")


async def _collect(stt, until, timeout=5.0):
    out = []

    async def run():
        async for ev in stt.events():
            out.append(ev)
            if until(out):
                return

    await asyncio.wait_for(run(), timeout)
    return out


def _client(fake, **kw):
    return RealtimeSTT(KEY, base_url=fake.base_url, keyterms=["photosynthesis"], **kw)


def test_stream_partials_finals_and_end(fake_sarvam):
    async def scenario():
        stt = _client(fake_sarvam)
        await stt.start()
        await stt.send_audio(VOICED[:1000])  # below one chunk: buffered, not sent
        await asyncio.sleep(0.1)
        assert fake_sarvam.state.audio_frames == 0
        await stt.send_audio(VOICED[1000:] + VOICED)
        await stt.send_audio(SILENT)
        events = await _collect(stt, lambda evs: evs[-1].kind == "final")
        await stt.close()
        rest = await _collect(stt, lambda evs: evs[-1].kind == "closed")
        return stt, events + rest

    stt, events = asyncio.run(scenario())
    kinds = [e.kind for e in events]
    assert kinds[0] == "ready"
    assert kinds.index("speech_start") < kinds.index("partial") < kinds.index("speech_end") < kinds.index("final")
    assert [e.text for e in events if e.kind == "partial"] == ["u0 p1", "u0 p2"]
    assert stt.transcript == "u0 final"
    assert kinds[-1] == "closed"
    st = fake_sarvam.state
    assert st.audio_frames == 3 and st.audio_bytes == 3 * CHUNK_BYTES
    assert st.got_end == 1
    assert st.stt_headers[0]["api-subscription-key"] == KEY
    assert st.stt_queries[0]["mode"] == "codemix"
    assert json.loads(st.stt_queries[0]["keyterms"]) == ["photosynthesis"]


def test_drop_reconnects_and_keeps_the_transcript(fake_sarvam):
    fake_sarvam.state.drop_first_after = 2  # server closes after voiced + silent

    async def scenario():
        stt = _client(fake_sarvam, reconnect_delay_s=0.05)
        await stt.start()
        await stt.send_audio(VOICED)
        await stt.send_audio(SILENT)
        await _collect(stt, lambda evs: any(e.kind == "ready" and e.reconnected for e in evs))
        await stt.send_audio(VOICED)
        await stt.send_audio(SILENT)
        events = await _collect(stt, lambda evs: evs[-1].kind == "final")
        await stt.close()
        return stt, events

    stt, events = asyncio.run(scenario())
    assert fake_sarvam.state.stt_connections == 2
    assert stt.reconnects == 1
    assert stt.finals == ["u0 final", "u0 final"]
    # utterance numbers keep counting across the new socket
    assert events[-1].utterance == 1


def test_bad_key_is_fatal_and_does_not_reconnect(fake_sarvam):
    async def scenario():
        stt = RealtimeSTT("wrong-key", base_url=fake_sarvam.base_url, reconnect_delay_s=0.01)
        await stt.start()
        return await _collect(stt, lambda evs: evs[-1].kind == "closed")

    events = asyncio.run(scenario())
    errors = [e for e in events if e.kind == "error"]
    assert errors and errors[0].code == "invalid_subscription_key" and errors[0].fatal
    assert fake_sarvam.state.stt_connections == 1


def test_keepalive_sends_silence_when_the_mic_is_quiet(fake_sarvam):
    async def scenario():
        stt = _client(fake_sarvam, keepalive_s=0.3)
        await stt.start()
        await asyncio.sleep(1.2)
        await stt.close()

    asyncio.run(scenario())
    assert fake_sarvam.state.silent_frames >= 1


def test_build_url_carries_stream_type_and_tuning_knobs():
    from urllib.parse import parse_qs, urlsplit

    from app.voice.stt import build_url

    url = build_url("https://api.sarvam.ai", model="saaras:v4", mode="codemix", language_code="ta-IN",
                    stream_type="fast", extra_query={"silence_duration_ms": "400",
                                                     "min_speech_duration_ms": "100"})
    q = parse_qs(urlsplit(url).query)
    assert q["stream_type"] == ["fast"]
    assert q["silence_duration_ms"] == ["400"] and q["min_speech_duration_ms"] == ["100"]


def test_session_uses_the_tuned_defaults_from_settings():
    from app.config import load_settings

    s = load_settings({})
    assert (s.stt_stream_type, s.stt_silence_ms, s.stt_min_speech_ms) == ("fast", 400, 100)
    s = load_settings({"STT_STREAM_TYPE": "balanced", "STT_SILENCE_DURATION_MS": "700",
                       "STT_MIN_SPEECH_DURATION_MS": "oops"})
    assert (s.stt_stream_type, s.stt_silence_ms, s.stt_min_speech_ms) == ("balanced", 700, 100)
