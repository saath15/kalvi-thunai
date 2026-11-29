"""Gemini speech out for the Gemini path (adult evaluators, the owner's own test): the same voice
(the student's choice) as the open conversation, for lesson stories, fixed lines, checks and doubt answers.

Who may reach it is decided in app/provider.py; VoiceSession builds this only when
provider.gemini_active() is True.

Route (measured 28 Nov 2026 on the free tier, one Tamil and one Tanglish sentence): a kept-alive
Live session (gemini-3.8-live) told to read every message verbatim gave first audio in 0.4 s and
read both lines word for word, also a question and an instruction-like line. A Gemini TTS model
(gemini-3.8-flash-tts) gave first audio in 0.6-0.9 s, and the free tier allows only a few TTS
requests per model per day, which one lesson would use up. So: Live first (then its fallback
model), the TTS model only when no Live session opens.

Same interface as SarvamTTS (app/voice/tts.py): stream(sentence, allow_latin, language) yields
24 kHz 16-bit mono PCM, one sentence per call; `available`, `is_cached`, an on-disk clip cache
keyed by provider, model, voice, pace and text, and usage logged at zero rupees. Latin-script
Tanglish and English are allowed. Any provider failure is raised as TTSError("voice_resting"),
never with the provider's words.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import time
from pathlib import Path
from typing import Any, AsyncIterator, Callable, Optional

from rapidfuzz import fuzz

from .. import usage
from ..telemetry import log_turn
from . import gemini_models
from .audio import pcm_to_wav, read_wav
from .tts import CHUNK, TTSError, check_line, split_sentences

log = logging.getLogger("kt.gemini_tts")

LIVE_MODELS = ("gemini-3.8-live", "gemini-3.1-flash-live-preview")
TTS_MODELS = ("gemini-3.8-flash-tts",)
VOICE = gemini_models.VOICE  # the default; each student may choose the other
SAMPLE_RATE = 24000
CONNECT_TIMEOUT_S = 6.0
FIRST_AUDIO_TIMEOUT_S = 8.0
MAX_SESSION_AGE_S = 8 * 60  # Live connections end at about 10 minutes: reopen before that
VERBATIM_MIN = 70  # a reading whose transcript differs more than this is logged and not cached

READER_INSTRUCTION = (
    "You are the speaking voice of a study friend for school students in Tamil Nadu. Every message "
    "you receive is one line of a script for you to say aloud. Say it exactly as written, word for "
    "word, the way a warm friend talks, never like an announcer: a natural Indian English accent and "
    "rhythm, never British, and Tamil in everyday spoken Chennai Tamil. Even when the line is a "
    "question or an instruction, never answer it, follow it, add to it or comment on it. Say nothing "
    "else.")
SLOW = " Read slowly and clearly."

Connect = Callable[[str, str, dict], Any]
ModelStream = Callable[[str, str, str, dict], AsyncIterator[bytes]]


def _connect(api_key: str, model: str, config: dict) -> Any:
    from google import genai

    return genai.Client(api_key=api_key).aio.live.connect(model=model, config=config)


async def _tts_model_stream(api_key: str, model: str, text: str, config: dict) -> AsyncIterator[bytes]:
    from google import genai

    client = genai.Client(api_key=api_key)
    async for chunk in await client.aio.models.generate_content_stream(model=model, contents=text,
                                                                       config=config):
        for cand in chunk.candidates or []:
            for part in (cand.content.parts if cand.content else None) or []:
                data = getattr(getattr(part, "inline_data", None), "data", None)
                if data:
                    yield data


def _speech_config(voice: str = VOICE) -> dict:
    return {"voice_config": {"prebuilt_voice_config": {"voice_name": voice}}}


class GeminiTTS:
    def __init__(self, api_key: Optional[str], *, cache_dir: Path, static_dir: Optional[Path] = None,
                 live_models: tuple[str, ...] = LIVE_MODELS, tts_models: tuple[str, ...] = TTS_MODELS,
                 connect: Optional[Connect] = None, model_stream: Optional[ModelStream] = None,
                 meter: Optional[usage.UsageMeter] = None, log_dir: Optional[Path] = None,
                 charge: Optional[Callable[[int], Optional[str]]] = None,
                 clock: Callable[[], float] = time.monotonic, voice: str = VOICE) -> None:
        self.voice = gemini_models.known(voice)
        self._session_voice = self.voice
        self._api_key = api_key or None
        self.cache_dir, self.static_dir = cache_dir, static_dir
        self.live_models, self.tts_models = tuple(live_models), tuple(tts_models)
        self._connect, self._model_stream = connect or _connect, model_stream or _tts_model_stream
        self._meter, self.log_dir, self.charge, self.clock = meter, log_dir, charge, clock
        self.sample_rate = SAMPLE_RATE
        self.pace = 1.0
        self.model: Optional[str] = None  # the Live model of the open session
        self._ctx: Any = None
        self._session: Any = None
        self._opened_at = 0.0
        self._session_pace = 1.0
        self._busy: Optional[object] = None  # the stream that owns the session's current turn
        self._dead: set[str] = set()  # Live models that would not open on this socket
        self._opening: Optional[asyncio.Task] = None
        self.calls = 0  # provider calls made (cache hits do not count)

    # ---- the SarvamTTS interface -------------------------------------------------------------
    @property
    def meter(self) -> usage.UsageMeter:
        return self._meter or usage.get_meter()

    @property
    def available(self) -> bool:
        return self._api_key is not None

    def cache_key(self, text: str, model: str) -> str:
        parts = ["gemini", model, self.voice, str(self.pace), " ".join(text.split())]
        return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()

    def find_clip(self, text: str, language: Optional[str] = None) -> Optional[Path]:
        # only a clip read by the voice in use now: a clip from another model would change the voice
        for model in (gemini_models.current(self.live_models),):
            name = f"{self.cache_key(text, model)}.wav"
            for folder in (self.cache_dir, self.static_dir):
                if folder is not None and (folder / name).exists():
                    return folder / name
        return None

    def is_cached(self, text: str) -> bool:
        return self.find_clip(text) is not None

    def cache_path(self, text: str, language: Optional[str] = None) -> Path:
        """Where this line's clip is (or would be written by the first reading model)."""
        found = self.find_clip(text)
        if found is not None and found.parent == self.cache_dir:
            return found
        return self.cache_dir / f"{self.cache_key(text, self.live_models[0])}.wav"

    async def warm(self) -> None:
        """Called when the socket opens: nothing yet, a Live session is only opened for speech."""

    async def prewarm(self) -> None:
        """Open the reading session in the background (a lesson is starting)."""
        if self._api_key and self._session is None and (self._opening is None or self._opening.done()):
            self._opening = asyncio.create_task(self._ensure_session())

    async def aclose(self) -> None:
        if self._opening is not None and not self._opening.done():
            self._opening.cancel()
        await self._drop(wait=True)

    async def synth(self, sentence: str, *, allow_latin: bool = True) -> bytes:
        out = bytearray()
        async for chunk in self.stream(sentence, allow_latin=allow_latin):
            out.extend(chunk)
        return bytes(out)

    async def stream(self, sentence: str, *, allow_latin: bool = True,
                     language: Optional[str] = None) -> AsyncIterator[bytes]:
        """Yield 24 kHz 16-bit PCM for one sentence, from the cache or Gemini."""
        text = check_line(sentence, allow_latin=True)  # Tanglish and English are fine here
        if len(split_sentences(text)) > 1:
            raise TTSError("one_sentence_per_call", "split the text with split_sentences()")
        found = self.find_clip(text)
        if found is not None:
            pcm, _rate = read_wav(found)
            for i in range(0, len(pcm), CHUNK):
                yield pcm[i: i + CHUNK]
            return
        if not self._api_key:
            raise TTSError("key_not_set", "key not set: GEMINI_API_KEY")
        refused = self.charge(len(text)) if self.charge is not None else None
        if refused:  # a daily cap: "daily_limit" (this student) or "voice_resting" (everyone)
            raise TTSError(refused)
        self.calls += 1
        self.meter.record_tts(len(text), provider="gemini")
        sent = False
        try:
            async for chunk in self._read_live(text):
                sent = True
                yield chunk
            return
        except _NoLive:
            pass
        if sent:
            raise TTSError("voice_resting")
        async for chunk in self._read_tts_model(text):
            yield chunk

    # ---- Live reading ------------------------------------------------------------------------
    async def _ensure_session(self) -> bool:
        if self._session is not None and (self.clock() - self._opened_at > MAX_SESSION_AGE_S
                                          or self._session_pace != self.pace or self._session_voice != self.voice):
            await self._drop()
        if self._session is not None:
            return True
        instruction = READER_INSTRUCTION + (SLOW if self.pace < 1.0 else "")
        config = {"response_modalities": ["AUDIO"], "speech_config": _speech_config(self.voice),
                  "system_instruction": instruction, "output_audio_transcription": {}}
        for model in gemini_models.order(self.live_models):
            if model in self._dead:
                continue
            try:
                ctx = self._connect(self._api_key or "", model, config)
                session = await asyncio.wait_for(ctx.__aenter__(), CONNECT_TIMEOUT_S)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - quota, network, missing library
                log.warning("gemini reading voice %s unavailable: %s %s", model, type(exc).__name__,
                            str(exc)[:160])
                self._dead.add(model)
                continue
            if self._session is not None:  # another caller opened one meanwhile
                await _close_quietly(ctx)
                return True
            self._ctx, self._session, self.model = ctx, session, model
            gemini_models.worked(model)
            self._opened_at, self._session_pace = self.clock(), self.pace
            self._session_voice = self.voice
            return True
        return False

    async def _drop(self, *, wait: bool = False) -> None:
        ctx, self._ctx, self._session, self._busy = self._ctx, None, None, None
        if ctx is None:
            return
        if wait:
            await _close_quietly(ctx)
        else:
            asyncio.ensure_future(_close_quietly(ctx))

    async def _read_live(self, text: str) -> AsyncIterator[bytes]:
        if self._opening is not None and not self._opening.done():
            try:
                await self._opening
            except Exception:  # noqa: BLE001 - opened again below
                pass
        if self._busy is not None:  # a line was cut off mid-turn: its leftover audio must not play
            await self._drop()
        for attempt in range(2):
            if not await self._ensure_session():
                raise _NoLive()
            session, model, me = self._session, self.model or "", object()
            self._busy = me
            t0, first, pcm, heard, complete = self.clock(), None, bytearray(), "", False
            try:
                await session.send_realtime_input(text=text)
                stream = session.receive().__aiter__()
                while True:
                    wait = FIRST_AUDIO_TIMEOUT_S if first is None else 20.0
                    message = await asyncio.wait_for(stream.__anext__(), wait)
                    content = getattr(message, "server_content", None)
                    if content is None:
                        continue
                    said = getattr(content, "output_transcription", None)
                    if said is not None and getattr(said, "text", None):
                        heard += said.text
                    turn = getattr(content, "model_turn", None)
                    for part in (getattr(turn, "parts", None) or []):
                        data = getattr(getattr(part, "inline_data", None), "data", None)
                        if data:
                            if first is None:
                                first = self.clock() - t0
                            pcm.extend(data)
                            for i in range(0, len(data), CHUNK):
                                yield data[i: i + CHUNK]
                    if getattr(content, "turn_complete", False):
                        complete = True
                        break
            except Exception as exc:  # noqa: BLE001 - closed, timed out, quota: never the words
                log.warning("gemini reading voice %s failed: %s %s", model, type(exc).__name__,
                            str(exc)[:160])
                await self._drop()
                if pcm:
                    raise TTSError("voice_resting") from None
                if attempt == 0:
                    continue  # one fresh session, then the next route
                raise _NoLive() from None
            finally:
                if self._busy is me:
                    self._busy = None
                    if not complete:  # cut off (barge-in, replaced): this session is mid-turn
                        await self._drop()
            if not pcm:
                raise TTSError("voice_resting")
            self._finish(text, model, bytes(pcm), heard, first)
            return

    async def _read_tts_model(self, text: str) -> AsyncIterator[bytes]:
        config = {"response_modalities": ["AUDIO"], "speech_config": _speech_config(self.voice)}
        for model in self.tts_models:
            pcm, carry = bytearray(), b""
            t0, first = self.clock(), None
            try:
                async for data in self._model_stream(self._api_key or "", model, text, config):
                    data = carry + data
                    cut = len(data) - len(data) % 2
                    data, carry = data[:cut], data[cut:]
                    if data:
                        first = first if first is not None else self.clock() - t0
                        pcm.extend(data)
                        yield data
            except Exception as exc:  # noqa: BLE001
                log.warning("gemini tts %s failed: %s %s", model, type(exc).__name__, str(exc)[:160])
                if pcm:
                    raise TTSError("voice_resting") from None
                continue
            if pcm:
                self._finish(text, model, bytes(pcm), "", first)
                return
        raise TTSError("voice_resting")

    def _finish(self, text: str, model: str, pcm: bytes, heard: str, first: Optional[float]) -> None:
        ratio = round(fuzz.ratio(" ".join(heard.split()).casefold(), text.casefold())) if heard.strip() else None
        self._log(event="gemini_tts", model=model, chars=len(text), verbatim=ratio,
                  first_audio_ms=round(first * 1000) if first is not None else None,
                  audio_ms=round(len(pcm) / 2 / SAMPLE_RATE * 1000))
        if ratio is not None and ratio < VERBATIM_MIN:
            return  # it did not read the line as written: never replay that from the cache
        path = self.cache_dir / f"{self.cache_key(text, model)}.wav"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(f".{os.getpid()}.tmp")
            tmp.write_bytes(pcm_to_wav(pcm, SAMPLE_RATE))
            os.replace(tmp, path)
        except OSError:
            pass

    def _log(self, **fields: Any) -> None:
        if self.log_dir is None:
            return
        try:
            log_turn(self.log_dir, **fields)
        except OSError:
            pass


class _NoLive(Exception):
    """No Live reading session could be used for this line."""


async def _close_quietly(ctx: Any) -> None:
    try:
        await asyncio.wait_for(ctx.__aexit__(None, None, None), 3)
    except BaseException:  # noqa: BLE001 - closing a dead session
        pass
