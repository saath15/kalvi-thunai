"""Gemini listening (app/voice/gemini_stt.py) against an in-process fake of Gemini Live."""

import asyncio
import contextvars
from types import SimpleNamespace as NS

from app import provider, usage
from app.config import load_settings
from app.voice.gemini_stt import MODELS, GeminiSTT

from .fake_gemini import FakeLive, audio_msg, heard_msg

PCM = b"\x00\x00" * 1600  # 100 ms


def activity(kind):
    return NS(voice_activity=NS(voice_activity_type=kind), server_content=None)


def complete():
    return NS(voice_activity=None, server_content=NS(input_transcription=None, generation_complete=True,
                                                     turn_complete=False))


def drain(stt):
    out = []
    while not stt._events.empty():
        out.append(stt._events.get_nowait())
    return [(e.kind, e.text) for e in out]


def test_messages_become_the_stt_events_the_session_expects():
    stt = GeminiSTT("k", connect=FakeLive().connect)
    stt.handle(activity("ACTIVITY_START"))
    stt.handle(heard_msg("Photosynthesis leaf "))
    stt.handle(heard_msg("food make பண்ணும்."))
    stt.handle(complete())
    stt.handle(activity("ACTIVITY_END"))
    stt.handle(heard_msg("Ilai pachai", finished=True))
    assert drain(stt) == [
        ("speech_start", ""), ("partial", "Photosynthesis leaf"),
        ("partial", "Photosynthesis leaf food make பண்ணும்."),
        ("speech_end", ""), ("final", "Photosynthesis leaf food make பண்ணும்."),
        ("speech_start", ""), ("partial", "Ilai pachai"), ("speech_end", ""), ("final", "Ilai pachai")]
    assert stt.transcript == "Photosynthesis leaf food make பண்ணும். Ilai pachai"


def test_whatever_the_model_says_back_is_never_an_event():
    stt = GeminiSTT("k", connect=FakeLive().connect)
    stt.handle(audio_msg(b"\x01\x00" * 100))
    stt.handle(NS(voice_activity=None, server_content=NS(model_turn=NS(parts=[NS(text="Sure, here is")]),
                                                         input_transcription=None, output_transcription=NS(text="Sure"))))
    assert drain(stt) == []


def test_a_quiet_gap_after_words_makes_the_final():
    async def run():
        stt = GeminiSTT("k", connect=FakeLive().connect, quiet_final_s=0.2)
        await stt.start()
        stt.handle(heard_msg("Sooriya oli"))
        await asyncio.sleep(0.5)
        await stt.close()
        return [(e.kind, e.text) async for e in stt.events()]

    kinds = asyncio.run(run())
    assert ("final", "Sooriya oli") in kinds and kinds[-1][0] == "closed"


def test_streams_audio_to_the_transcription_model_and_closes_cleanly():
    fake = FakeLive()
    fake.heard = ["Photosynthesis leaf"]
    meter = usage.UsageMeter(None, persist=False)

    async def run():
        stt = GeminiSTT("k", connect=fake.connect, meter=meter, silence_ms=400)
        await stt.start()
        for _ in range(10):
            await stt.send_audio(PCM)
        await asyncio.sleep(0.05)
        await stt.close()
        return stt, [(e.kind, e.text) async for e in stt.events()]

    stt, events = asyncio.run(run())
    model, config = fake.connects[0]
    assert model == MODELS[0] == "gemini-3.5-transcribe-live"
    assert config["response_modalities"] == ["TEXT"] and "input_audio_transcription" in config
    assert config["realtime_input_config"]["automatic_activity_detection"]["silence_duration_ms"] == 400
    assert events[0] == ("ready", "") and ("final", "Photosynthesis leaf") in events and events[-1][0] == "closed"
    assert "stream_end" in fake.sessions[0].activity and fake.sessions[0].closed
    assert stt.audio_bytes_sent == 10 * len(PCM)
    assert meter.used_inr == 0


def test_falls_back_to_a_silent_talk_model():
    fake = FakeLive()
    fake.refuse.add(MODELS[0])

    async def run():
        stt = GeminiSTT("k", connect=fake.connect)
        await stt.start()
        await stt.close()

    asyncio.run(run())
    model, config = fake.connects[1]
    assert model == MODELS[1] and config["response_modalities"] == ["AUDIO"]
    assert "Never speak" in config["system_instruction"]


def test_a_drop_reconnects_and_keeps_what_was_heard():
    fake = FakeLive()

    async def run():
        stt = GeminiSTT("k", connect=fake.connect, reconnect_delay_s=0)
        await stt.start()
        stt.handle(heard_msg("first part"))
        fake.sessions[0].queue.put_nowait(None)  # the socket drops
        await asyncio.sleep(0.1)
        await stt.send_audio(PCM)
        await stt.close()
        return stt, [(e.kind, e.text) async for e in stt.events()]

    stt, events = asyncio.run(run())
    assert ("reconnecting", "") in [(k, "") for k, _ in events if k == "reconnecting"]
    assert len(fake.sessions) == 2 and stt.transcript == "first part"


def test_the_voice_session_listens_with_gemini_behind_the_gate_and_rests_on_failure(tmp_path):
    from app.voice.session import VoiceSession

    sent = []

    async def send_json(m):
        sent.append(m)

    async def send_bytes(_):
        sent.append("bytes")

    s = load_settings({"DATA_DIR": str(tmp_path), "LOG_DIR": str(tmp_path / "logs"), "GEMINI_API_KEY": "fake"})

    async def main():
        provider.use_gemini(True)
        session = VoiceSession(send_json, send_bytes, s)
        fake = FakeLive()
        fake.refuse.update(MODELS)
        session._stt_factory = lambda terms: GeminiSTT("fake", connect=fake.connect)
        ok = await session.start_listening([], "teach")
        live = FakeLive()
        live.heard = ["Ilai pachai"]
        session._stt_factory = lambda terms: GeminiSTT("fake", connect=live.connect)
        ok2 = await session.start_listening([], "teach")
        assert isinstance(session._default_stt([]), GeminiSTT)
        for _ in range(3):
            await session.handle_audio(PCM)
        live.sessions[0].queue.put_nowait(audio_msg(b"\x01\x00" * 50))  # a reply: dropped
        await asyncio.sleep(0.05)
        await session.close()
        return ok, ok2

    ok, ok2 = contextvars.copy_context().run(asyncio.run, main())
    assert ok is False and ok2 is True
    errors = [m for m in sent if isinstance(m, dict) and m.get("type") == "error"]
    assert errors[0]["code"] == "voice_resting" and "quota" not in str(errors)
    assert "bytes" not in sent  # nothing heard on the listening connection is played
    assert any(m.get("type") == "caption" and m.get("text") == "Ilai pachai" for m in sent if isinstance(m, dict))
