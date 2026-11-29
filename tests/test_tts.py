"""Sarvam TTS client and clip cache against the local protocol fake."""

import asyncio

import pytest

from app.voice.audio import pcm_to_wav, read_wav, wav_data_offset
from app.voice.tts import MAX_CHARS, SarvamTTS, TTSError, check_line, split_sentences

from .fake_sarvam import KEY

LINE = "இப்போ நீ டீச்சர், நான் ஸ்டூடன்ட்."


def make(fake, tmp_path, key=KEY):
    return SarvamTTS(key, cache_dir=tmp_path / "cache", base_url=fake.base_url if fake else "http://127.0.0.1:9")


def chunks(tts, text, **kw):
    async def run():
        return [c async for c in tts.stream(text, **kw)]

    return asyncio.run(run())


def test_lines_must_be_tamil_script_and_short():
    assert check_line("  வணக்கம்!  ") == "வணக்கம்!"
    for bad in ("", "   ", "photosynthesis-ல இலை", "12345"):
        with pytest.raises(TTSError):
            check_line(bad)
    with pytest.raises(TTSError) as exc:
        check_line("அ" * (MAX_CHARS + 1))
    assert exc.value.code == "too_long"
    assert check_line("photosynthesis", allow_latin=True) == "photosynthesis"


def test_split_sentences():
    text = "நீ தனியா இல்ல. பெரியவங்க கிட்ட பேசு! சரியா? ஒரு நிமிஷம், யோசிக்கறேன்..."
    assert split_sentences(text) == ["நீ தனியா இல்ல.", "பெரியவங்க கிட்ட பேசு!", "சரியா?", "ஒரு நிமிஷம், யோசிக்கறேன்..."]


def test_stream_sends_documented_request_and_aligned_pcm(fake_sarvam, tmp_path):
    tts = make(fake_sarvam, tmp_path)
    out = chunks(tts, LINE)
    assert out and all(len(c) % 2 == 0 for c in out)
    req = fake_sarvam.state.tts_requests[0]
    assert req["headers"]["api-subscription-key"] == KEY
    body = req["body"]
    assert body["text"] == LINE
    assert body["model"] == "bulbul:v3"
    assert body["language_code"] == "ta-IN"
    assert body["output_audio_codec"] == "linear16"
    assert (body["model"], body["speaker"]) == ("bulbul:v3", "ishita")
    total = sum(len(c) for c in out)
    pcm, rate = read_wav(tts.cache_path(LINE))
    assert len(pcm) == total and rate == tts.sample_rate


def test_second_call_comes_from_the_cache(fake_sarvam, tmp_path):
    tts = make(fake_sarvam, tmp_path)
    first = b"".join(chunks(tts, LINE))
    second = b"".join(chunks(tts, LINE))
    assert first == second
    assert len(fake_sarvam.state.tts_requests) == 1
    assert tts.calls == 1


def test_cached_clip_plays_without_a_key(fake_sarvam, tmp_path):
    keyed = make(fake_sarvam, tmp_path)
    asyncio.run(keyed.synth(LINE))
    keyless = make(fake_sarvam, tmp_path, key=None)
    assert not keyless.available
    assert asyncio.run(keyless.synth(LINE))
    with pytest.raises(TTSError) as exc:
        asyncio.run(keyless.synth("வணக்கம்!"))
    assert exc.value.code == "key_not_set"


def test_wav_header_from_the_provider_is_stripped(fake_sarvam, tmp_path):
    fake_sarvam.state.tts_wav_header = True
    tts = make(fake_sarvam, tmp_path)
    pcm = b"".join(chunks(tts, LINE))
    assert not pcm.startswith(b"RIFF")
    assert len(pcm) == (fake_sarvam.state.tts_chunks * fake_sarvam.state.tts_chunk_bytes) // 2 * 2


def test_provider_error_is_reported_and_not_cached(fake_sarvam, tmp_path):
    fake_sarvam.state.tts_status = 500
    tts = make(fake_sarvam, tmp_path)
    with pytest.raises(TTSError) as exc:
        chunks(tts, LINE)
    assert exc.value.code == "http_500"
    assert not tts.is_cached(LINE)


def test_unreachable_provider_is_tts_unavailable(tmp_path):
    tts = SarvamTTS(KEY, cache_dir=tmp_path, base_url="http://127.0.0.1:1", timeout_s=2)
    with pytest.raises(TTSError) as exc:
        chunks(tts, LINE)
    assert exc.value.code == "tts_unavailable"


def test_one_sentence_per_call(fake_sarvam, tmp_path):
    with pytest.raises(TTSError) as exc:
        chunks(make(fake_sarvam, tmp_path), "நீ தனியா இல்ல. பெரியவங்க கிட்ட பேசு.")
    assert exc.value.code == "one_sentence_per_call"


def test_cache_key_depends_on_voice_and_text(tmp_path):
    a = SarvamTTS(None, cache_dir=tmp_path)
    b = SarvamTTS(None, cache_dir=tmp_path, speaker="vijay_ta_narration")
    assert a.cache_key(LINE) != b.cache_key(LINE)
    assert a.cache_key(LINE) == a.cache_key(f"  {LINE} ")


def test_wav_helpers_round_trip():
    pcm = b"\x01\x00\x02\x00"
    wav = pcm_to_wav(pcm, 16000)
    assert wav_data_offset(wav) == len(wav) - len(pcm)
    assert wav_data_offset(b"RI") == -1
    assert wav_data_offset(b"\x00\x01\x02\x03") is None


def test_warm_builds_the_client_once_and_skips_without_a_key(fake_sarvam, tmp_path):
    async def run():
        tts = make(fake_sarvam, tmp_path)
        await tts.warm()
        first = tts._client
        await tts.warm()
        same = tts._client is first
        await tts.synth(LINE)
        used = tts._client is first
        await tts.aclose()
        keyless = make(fake_sarvam, tmp_path, key=None)
        await keyless.warm()
        return first is not None and same and used, keyless._client

    ok, keyless_client = asyncio.run(run())
    assert ok and keyless_client is None


def test_committed_clips_play_with_no_key_and_no_cache(tmp_path):
    from app.voice.audio import pcm_to_wav

    line = "வணக்கம் கவிதா"
    maker = SarvamTTS(None, cache_dir=tmp_path / "cache", static_dir=tmp_path / "clips")
    clips = tmp_path / "clips"
    clips.mkdir()
    (clips / maker.cache_path(line).name).write_bytes(pcm_to_wav(b"\x01\x00" * 2400, maker.sample_rate))
    assert maker.is_cached(line)
    assert asyncio.run(maker.synth(line))  # no key, no cache entry: served from the committed clips
    with pytest.raises(TTSError) as err:
        asyncio.run(maker.synth("வேறு ஒரு வரி"))
    assert err.value.code == "key_not_set"
