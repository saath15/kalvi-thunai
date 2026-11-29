"""Gemini speech to text for the Gemini path, with the events of app/voice/stt.py.

Who may reach it is decided in app/provider.py; VoiceSession builds this only when
provider.gemini_active() is True.

One Gemini Live session per listening stream, input transcription on. First choice is the
transcription-only Live model (gemini-3.5-transcribe-live: measured 28 Nov 2026 on
tests/audio/tanglish.wav, the transcript "Photosynthesis leaf சூரிய ஒளியை வச்சு food make
பண்ணும்." arrived 0.8 s after the speech ended, with no reply). When it will not open, the talk
model is used with input transcription and an instruction to stay silent. Whatever a model says
back on this connection (audio or text) is dropped here and never played.

Events (SttEvent): ready, speech_start / speech_end (Gemini's voice activity), partial (the
utterance so far), final (transcription finished, generation complete, or a short quiet gap after
the last words), reconnecting, error, closed. A provider failure is reported only as the code
"voice_resting", never with the provider's words.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from typing import Any, AsyncIterator, Callable, Optional

from .. import usage
from .stt import CHUNK_BYTES, SAMPLE_RATE, SttEvent

log = logging.getLogger("kt.gemini_stt")

MODELS = ("gemini-3.5-transcribe-live", "gemini-3.1-flash-live-preview")
CONNECT_TIMEOUT_S = 6.0
QUIET_FINAL_S = 1.2  # words, then nothing for this long: the utterance is final
LISTEN_ONLY = ("You only listen. The user's speech is transcribed by the system. Never speak or reply; "
               "produce no output at all.")

Connect = Callable[[str, str, dict], Any]


def _connect(api_key: str, model: str, config: dict) -> Any:
    from google import genai

    return genai.Client(api_key=api_key).aio.live.connect(model=model, config=config)


def _activity(message: Any) -> Optional[str]:
    """'start', 'end', '' (an activity message of unknown type) or None (not one)."""
    va = getattr(message, "voice_activity", None)
    if va is None:
        return None
    kind = str(getattr(va, "voice_activity_type", "") or "")
    if kind.endswith("ACTIVITY_START"):
        return "start"
    if kind.endswith("ACTIVITY_END"):
        return "end"
    return ""


class GeminiSTT:
    """Usage like RealtimeSTT: await start(); send_audio(pcm); iterate events(); await close()."""

    def __init__(self, api_key: str, *, models: tuple[str, ...] = MODELS, connect: Connect = _connect,
                 silence_ms: int = 500, max_reconnects: int = 2, reconnect_delay_s: float = 0.3,
                 quiet_final_s: float = QUIET_FINAL_S, meter: Any = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        if not api_key:
            raise ValueError("key not set")
        self._key = api_key
        self.models, self._connect = tuple(models), connect
        self.silence_ms = max(200, int(silence_ms))
        self.max_reconnects, self.reconnect_delay_s = max_reconnects, reconnect_delay_s
        self.quiet_final_s, self._meter, self.clock = quiet_final_s, meter, clock
        self.model: Optional[str] = None
        self._ctx: Any = None
        self._session: Any = None
        self._events: asyncio.Queue[SttEvent] = asyncio.Queue()
        self._tasks: list[asyncio.Task] = []
        self._buf = bytearray()
        self._backlog: deque[bytes] = deque(maxlen=20)
        self._send_lock = asyncio.Lock()
        self._closing = self._closed = False
        self._dead: set[str] = set()
        self._text = ""  # the utterance being heard
        self._last_word_at: Optional[float] = None
        self._speaking = False
        self._utt = 0
        self.finals: list[str] = []
        self.reconnects = 0
        self.audio_bytes_sent = 0
        self._usage_recorded = False

    # ---- public ---------------------------------------------------------------------------
    @property
    def transcript(self) -> str:
        return " ".join(t for t in self.finals if t)

    async def start(self) -> None:
        await self._open(reconnected=False)
        self._tasks.append(asyncio.create_task(self._quiet_watch(), name="gstt-quiet"))

    async def send_audio(self, pcm: bytes) -> None:
        if self._closing:
            return
        self._buf.extend(pcm)
        while len(self._buf) >= CHUNK_BYTES:
            chunk = bytes(self._buf[:CHUNK_BYTES])
            del self._buf[:CHUNK_BYTES]
            await self._send_chunk(chunk)

    async def events(self) -> AsyncIterator[SttEvent]:
        while True:
            ev = await self._events.get()
            yield ev
            if ev.kind == "closed":
                return

    async def close(self, timeout: float = 1.5) -> None:
        """Flush, end the audio stream, wait briefly for the last words, then close."""
        if self._closing:
            return
        self._closing = True
        session = self._session
        if session is not None:
            try:
                async with self._send_lock:
                    if self._buf:
                        await self._send_raw(bytes(self._buf))
                        self._buf.clear()
                    await session.send_realtime_input(audio_stream_end=True)
                if self._text.strip():
                    deadline = self.clock() + timeout
                    while self._text.strip() and self.clock() < deadline:
                        await asyncio.sleep(0.05)
            except Exception:  # noqa: BLE001 - closing
                pass
        self._final()
        for task in self._tasks:
            if task is not asyncio.current_task():
                task.cancel()
        await self._close_ctx()
        self._finish()
        self._record_usage()

    # ---- internals ------------------------------------------------------------------------
    def _emit(self, kind: str, **fields: Any) -> None:
        self._events.put_nowait(SttEvent(kind=kind, at=self.clock(), **fields))

    def _finish(self) -> None:
        if not self._closed:
            self._closed = True
            self._emit("closed")

    def _record_usage(self) -> None:
        if self._usage_recorded:
            return
        self._usage_recorded = True
        seconds = self.audio_bytes_sent / (SAMPLE_RATE * 2.0)
        if seconds > 0:
            (self._meter or usage.get_meter()).record_stt(seconds, provider="gemini")

    def config(self, model: str) -> dict:
        cfg: dict = {"input_audio_transcription": {},
                     "realtime_input_config": {"automatic_activity_detection": {
                         "silence_duration_ms": self.silence_ms, "prefix_padding_ms": 200}}}
        if "transcribe" in model:
            cfg["response_modalities"] = ["TEXT"]
        else:  # a talking model: it must stay silent, and whatever it says is dropped
            cfg["response_modalities"] = ["AUDIO"]
            cfg["system_instruction"] = LISTEN_ONLY
        return cfg

    async def _open(self, *, reconnected: bool) -> None:
        last: Optional[BaseException] = None
        for model in self.models:
            if model in self._dead:
                continue
            try:
                ctx = self._connect(self._key, model, self.config(model))
                session = await asyncio.wait_for(ctx.__aenter__(), CONNECT_TIMEOUT_S)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - quota, network, missing library
                log.warning("gemini listening %s unavailable: %s %s", model, type(exc).__name__, str(exc)[:160])
                self._dead.add(model)
                last = exc
                continue
            self._ctx, self._session, self.model = ctx, session, model
            self._tasks = [t for t in self._tasks if not t.done() and t.get_name() != "gstt-reader"]
            self._tasks.append(asyncio.create_task(self._reader(session), name="gstt-reader"))
            while self._backlog:
                await self._send_raw(self._backlog.popleft())
            self._emit("ready", reconnected=reconnected)
            return
        raise ConnectionError("no Gemini listening model opened") from last

    async def _close_ctx(self) -> None:
        ctx, self._ctx, self._session = self._ctx, None, None
        if ctx is not None:
            try:
                await asyncio.wait_for(ctx.__aexit__(None, None, None), 3)
            except BaseException:  # noqa: BLE001
                pass

    async def _send_chunk(self, chunk: bytes) -> None:
        if self._session is None:
            self._backlog.append(chunk)
            return
        try:
            async with self._send_lock:
                await self._send_raw(chunk)
        except Exception:  # noqa: BLE001 - the reader notices the drop and reconnects
            self._backlog.append(chunk)

    async def _send_raw(self, chunk: bytes) -> None:
        await self._session.send_realtime_input(audio={"data": chunk, "mime_type": f"audio/pcm;rate={SAMPLE_RATE}"})
        self.audio_bytes_sent += len(chunk)

    def _start_speech(self) -> None:
        if not self._speaking:
            self._speaking = True
            self._emit("speech_start", utterance=self._utt)

    def _end_speech(self) -> None:
        if self._speaking:
            self._speaking = False
            self._emit("speech_end", utterance=self._utt)

    def _final(self) -> None:
        text = " ".join(self._text.split())
        self._text, self._last_word_at = "", None
        if not text:
            return
        self._end_speech()
        self.finals.append(text)
        self._emit("final", text=text, utterance=self._utt)
        self._utt += 1

    def handle(self, message: Any) -> None:
        """One message from Gemini. Model output (audio, text) is ignored on purpose."""
        act = _activity(message)
        if act == "start" or (act == "" and not self._speaking):
            self._start_speech()
        elif act == "end" or act == "":
            self._end_speech()
        content = getattr(message, "server_content", None)
        if content is None:
            return
        heard = getattr(content, "input_transcription", None)
        text = getattr(heard, "text", None) if heard is not None else None
        if text:
            self._start_speech()
            self._text += text
            self._last_word_at = self.clock()
            self._emit("partial", text=" ".join(self._text.split()), utterance=self._utt)
        if (heard is not None and getattr(heard, "finished", False)) or \
                getattr(content, "generation_complete", False) or getattr(content, "turn_complete", False):
            self._final()

    async def _reader(self, session: Any) -> None:
        try:
            while not self._closing:
                got = False
                async for message in session.receive():  # one turn at a time
                    got = True
                    self.handle(message)
                if not got:
                    break
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            log.warning("gemini listening %s dropped: %s %s", self.model, type(exc).__name__, str(exc)[:160])
        if self._closing:
            return
        await self._reconnect()

    async def _reconnect(self) -> None:
        self._final()  # what was heard so far is kept
        await self._close_ctx()
        while self.reconnects < self.max_reconnects and not self._closing:
            self.reconnects += 1
            self._emit("reconnecting", detail=f"attempt {self.reconnects}")
            await asyncio.sleep(self.reconnect_delay_s * self.reconnects)
            self._dead.clear()  # a dropped session is not a refused model
            try:
                await self._open(reconnected=True)
                return
            except Exception:  # noqa: BLE001
                continue
        if not self._closing:
            self._closing = True
            self._emit("error", code="voice_resting", fatal=True)
            for task in self._tasks:
                if task is not asyncio.current_task():
                    task.cancel()
            self._finish()
            self._record_usage()

    async def _quiet_watch(self) -> None:
        try:
            while not self._closing:
                await asyncio.sleep(0.1)
                if self._last_word_at is not None and self.clock() - self._last_word_at >= self.quiet_final_s:
                    self._final()
        except asyncio.CancelledError:
            return
