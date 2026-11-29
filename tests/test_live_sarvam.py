"""Live Sarvam calls. Skipped unless KT_LIVE=1 and SARVAM_API_KEY is set in the main checkout's .env.

Kept to three short calls (free credit is small): one TTS line, one TTS call to make
tests/audio/tanglish.wav if it is missing, and one STT stream of that clip (about 5 s).
"""

import asyncio
import difflib
import re
from pathlib import Path

import pytest

from app.voice.audio import pcm_to_wav, read_wav, silence
from app.voice.stt import CHUNK_BYTES, RealtimeSTT
from app.voice.tts import SarvamTTS

pytestmark = pytest.mark.live

CLIP = Path(__file__).parent / "audio" / "tanglish.wav"
# Mixed Tamil and English, like the spec's "photosynthesis-la leaf food make pannum".
TANGLISH = "Photosynthesis-ல leaf சூரிய ஒளியை வெச்சு food make பண்ணும்."


def _near(word: str, target: str = "photosynthesis") -> bool:
    return difflib.SequenceMatcher(None, word.lower(), target).ratio() >= 0.75


def test_live_tts_short_line(live_sarvam_key, live_meter, tmp_path):
    tts = SarvamTTS(live_sarvam_key, cache_dir=tmp_path, meter=live_meter)
    pcm = asyncio.run(tts.synth("வணக்கம்!"))
    assert len(pcm) > tts.sample_rate * 2 * 0.2  # at least 0.2 s of audio


@pytest.fixture(scope="module")
def tanglish_clip(live_sarvam_key, live_meter, tmp_path_factory):
    if not CLIP.exists():
        tts = SarvamTTS(live_sarvam_key, cache_dir=tmp_path_factory.mktemp("tts"), sample_rate=16000,
                        meter=live_meter)
        pcm = asyncio.run(tts.synth(TANGLISH, allow_latin=True))
        CLIP.parent.mkdir(parents=True, exist_ok=True)
        CLIP.write_bytes(pcm_to_wav(pcm, 16000))
    return CLIP


def test_live_tanglish_clip_transcribes_photosynthesis(live_sarvam_key, live_meter, tanglish_clip):
    pcm, rate = read_wav(tanglish_clip)
    assert rate == 16000

    async def run():
        stt = RealtimeSTT(live_sarvam_key, keyterms=["photosynthesis", "leaf", "food"], meter=live_meter)
        await stt.start()
        events = []

        async def collect():
            async for ev in stt.events():
                events.append(ev)

        reader = asyncio.create_task(collect())
        audio = pcm + silence(1500)
        for i in range(0, len(audio), CHUNK_BYTES):
            await stt.send_audio(audio[i : i + CHUNK_BYTES])
            await asyncio.sleep(0.1)  # real time
        for _ in range(40):
            if stt.finals:
                break
            await asyncio.sleep(0.1)
        await stt.close()
        await asyncio.wait_for(reader, 5)
        return stt, events

    stt, events = asyncio.run(run())
    kinds = {e.kind for e in events}
    assert "final" in kinds, f"no final transcript; events: {sorted(kinds)}"
    words = re.findall(r"[A-Za-z]+", stt.transcript)
    assert any(_near(w) for w in words), "photosynthesis (or a near spelling) not in the transcript"
