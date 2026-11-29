"""Streaming client for Sarvam realtime speech to text.

Protocol (docs.sarvam.ai, api-reference/speech-to-text/transcribe/realtime/ws, checked 27 Nov 2026):

  wss://api.sarvam.ai/speech-to-text-realtime/ws?language_code=ta-IN&model=saaras:v4&mode=codemix
      &encoding=linear16&sample_rate=16000&keyterms=<JSON list, up to 50 x 64 chars>
  header  api-subscription-key: <key>

  client -> server, JSON text frames with an "event" field:
      {"event": "audio_input", "audio": "<base64 raw PCM>"}   (about 100 ms = 3200 bytes each)
      {"event": "ping"}   {"event": "end"}
  server -> client, JSON with an "event" field:
      session.begin {request_id, config}
      vad.speech_start / vad.speech_end {utterance_idx, confidence}
      transcript.partial / transcript.final {utterance_idx, text}
      pong, session.end {audio_duration_s, ...}, error {code, is_fatal, message}

The server closes the socket after 60 s without audio (close 1008, inactivity_timeout), so a
short silence frame is sent whenever the mic has been quiet for `keepalive_s`. An unexpected
close reconnects and keeps the transcript gathered so far.
"""

from __future__ import annotations

import asyncio
import base64
import json
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, AsyncIterator, Awaitable, Callable, Iterable, Optional
from urllib.parse import urlencode, urlsplit, urlunsplit

from .audio import silence

STT_PATH = "/speech-to-text-realtime/ws"
SAMPLE_RATE = 16000
CHUNK_BYTES = 3200  # 100 ms of 16 kHz mono 16-bit audio
MAX_KEYTERMS = 50
MAX_KEYTERM_CHARS = 64
# Errors and close codes that a reconnect cannot fix.
FATAL_CODES = {"invalid_request", "invalid_model", "invalid_subscription_key"}
NO_RETRY_CLOSE = {1003, 4000}


@dataclass
class SttEvent:
    kind: str  # ready, speech_start, speech_end, partial, final, error, reconnecting, closed
    text: str = ""
    utterance: int = -1
    code: str = ""
    detail: str = ""
    fatal: bool = False
    reconnected: bool = False
    at: float = 0.0  # time.monotonic() when received


def clean_keyterms(terms: Iterable[str]) -> list[str]:
    """Trim, drop blanks and duplicates, cap at 50 terms of at most 64 characters."""
    out: list[str] = []
    seen: set[str] = set()
    for term in terms:
        if not isinstance(term, str):
            continue
        term = " ".join(term.split())[:MAX_KEYTERM_CHARS]
        if term and term.lower() not in seen:
            seen.add(term.lower())
            out.append(term)
        if len(out) == MAX_KEYTERMS:
            break
    return out


def build_url(
    base_url: str,
    *,
    model: str,
    mode: str,
    language_code: str,
    sample_rate: int = SAMPLE_RATE,
    keyterms: Iterable[str] = (),
    stream_type: Optional[str] = None,
    extra_query: Optional[dict[str, str]] = None,
) -> str:
    parts = urlsplit(base_url)
    scheme = {"https": "wss", "http": "ws"}.get(parts.scheme, parts.scheme)
    query: dict[str, str] = {
        "language_code": language_code,
        "model": model,
        "mode": mode,
        "encoding": "linear16",
        "sample_rate": str(sample_rate),
    }
    if stream_type:
        query["stream_type"] = stream_type
    for key, value in (extra_query or {}).items():  # tuning knobs, e.g. silence_duration_ms
        query[str(key)] = str(value)
    terms = clean_keyterms(keyterms)
    if terms:
        query["keyterms"] = json.dumps(terms, ensure_ascii=False)
    path = parts.path.rstrip("/") + STT_PATH
    return urlunsplit((scheme, parts.netloc, path, urlencode(query), ""))


Connector = Callable[..., Awaitable[Any]]


async def _default_connect(url: str, headers: dict[str, str]) -> Any:
    from websockets.asyncio.client import connect

    return await connect(url, additional_headers=headers, open_timeout=10, max_size=2**20)


class RealtimeSTT:
    """One logical STT stream that survives socket drops.

    Usage: await start(); feed send_audio(pcm) as it arrives; iterate events(); await close().
    """

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = "https://api.sarvam.ai",
        model: str = "saaras:v4",
        mode: str = "codemix",
        language_code: str = "ta-IN",
        keyterms: Iterable[str] = (),
        keepalive_s: float = 15.0,
        max_reconnects: int = 3,
        reconnect_delay_s: float = 0.5,
        connect: Connector = _default_connect,
        meter: Any = None,
        stream_type: Optional[str] = None,
        extra_query: Optional[dict[str, str]] = None,
    ) -> None:
        if not api_key:
            raise ValueError("key not set")
        self._headers = {"api-subscription-key": api_key}
        self.url = build_url(
            base_url, model=model, mode=mode, language_code=language_code, keyterms=keyterms,
            stream_type=stream_type, extra_query=extra_query,
        )
        self.keepalive_s = keepalive_s
        self.max_reconnects = max_reconnects
        self.reconnect_delay_s = reconnect_delay_s
        self._connect = connect
        self._ws: Any = None
        self._buf = bytearray()
        self._backlog: deque[bytes] = deque(maxlen=20)  # up to 2 s held while reconnecting
        self._send_lock = asyncio.Lock()
        self._events: asyncio.Queue[SttEvent] = asyncio.Queue()
        self._tasks: list[asyncio.Task] = []
        self._closing = False
        self._closed = False
        self._last_audio = time.monotonic()
        self._utt_offset = 0  # utterance numbers keep counting across reconnects
        self._utt_max = -1
        self.finals: list[str] = []
        self.reconnects = 0
        self.audio_bytes_sent = 0
        self.billed_audio_s = 0.0
        self._meter = meter
        self._usage_recorded = False

    # ---- public ---------------------------------------------------------------------------
    @property
    def transcript(self) -> str:
        return " ".join(t for t in self.finals if t)

    async def start(self) -> None:
        await self._open(reconnected=False)
        self._tasks.append(asyncio.create_task(self._keepalive()))

    async def send_audio(self, pcm: bytes) -> None:
        """Buffer PCM and send it in 100 ms audio_input frames."""
        if self._closing:
            return
        self._last_audio = time.monotonic()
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

    async def close(self, timeout: float = 2.0) -> None:
        """Flush, send end, wait briefly for the final transcript, then close."""
        if self._closing:
            return
        self._closing = True
        ws = self._ws
        if ws is not None:
            try:
                async with self._send_lock:
                    if self._buf:
                        await self._send_raw(bytes(self._buf))
                        self._buf.clear()
                    await ws.send(json.dumps({"event": "end"}))
                reader = next((t for t in self._tasks if t.get_name() == "stt-reader"), None)
                if reader is not None:
                    await asyncio.wait_for(asyncio.shield(reader), timeout)
            except Exception:
                pass
            try:
                await ws.close()
            except Exception:
                pass
        for task in self._tasks:
            task.cancel()
        self._finish()
        self._record_usage()

    # ---- internals ------------------------------------------------------------------------
    def _record_usage(self) -> None:
        """Log the audio seconds once per stream (the server's figure, else bytes sent / 32000)."""
        if self._usage_recorded:
            return
        self._usage_recorded = True
        seconds = self.billed_audio_s or self.audio_bytes_sent / 32000.0
        if seconds > 0:
            from .. import usage

            (self._meter or usage.get_meter()).record_stt(seconds)

    def _emit(self, kind: str, **fields: Any) -> None:
        self._events.put_nowait(SttEvent(kind=kind, at=time.monotonic(), **fields))

    def _finish(self) -> None:
        if not self._closed:
            self._closed = True
            self._emit("closed")

    async def _open(self, *, reconnected: bool) -> None:
        self._ws = await self._connect(self.url, dict(self._headers))
        self._utt_offset = self._utt_max + 1
        reader = asyncio.create_task(self._reader(self._ws), name="stt-reader")
        self._tasks = [t for t in self._tasks if not t.done() and t.get_name() != "stt-reader"]
        self._tasks.append(reader)
        while self._backlog:
            await self._send_raw(self._backlog.popleft())
        self._emit("ready", reconnected=reconnected)

    async def _send_chunk(self, chunk: bytes) -> None:
        if self._ws is None:
            self._backlog.append(chunk)
            return
        try:
            async with self._send_lock:
                await self._send_raw(chunk)
        except Exception:
            self._backlog.append(chunk)  # the reader notices the drop and reconnects

    async def _send_raw(self, chunk: bytes) -> None:
        msg = {"event": "audio_input", "audio": base64.b64encode(chunk).decode("ascii")}
        await self._ws.send(json.dumps(msg))
        self.audio_bytes_sent += len(chunk)

    async def _keepalive(self) -> None:
        """Send 100 ms of silence when the mic has been quiet, so the 60 s timeout never hits."""
        try:
            while not self._closing:
                await asyncio.sleep(min(1.0, self.keepalive_s / 2))
                if self._ws is not None and time.monotonic() - self._last_audio >= self.keepalive_s:
                    self._last_audio = time.monotonic()
                    try:
                        async with self._send_lock:
                            await self._send_raw(silence(100, SAMPLE_RATE))
                    except Exception:
                        pass
        except asyncio.CancelledError:
            return

    def _utt(self, data: dict) -> int:
        try:
            idx = int(data.get("utterance_idx", 0)) + self._utt_offset
        except (TypeError, ValueError):
            idx = self._utt_offset
        self._utt_max = max(self._utt_max, idx)
        return idx

    async def _reader(self, ws: Any) -> None:
        fatal = False
        close_code: Optional[int] = None
        try:
            async for raw in ws:
                if isinstance(raw, bytes):
                    continue
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if not isinstance(msg, dict):
                    continue
                fatal = self._handle(msg) or fatal
                if fatal:
                    break
        except Exception:
            pass
        close_code = getattr(ws, "close_code", None)
        if self._closing or fatal or close_code in NO_RETRY_CLOSE:
            if not self._closing:
                self._closing = True
                for task in self._tasks:
                    if task is not asyncio.current_task():
                        task.cancel()
            self._finish()
            return
        await self._reconnect()

    def _handle(self, msg: dict) -> bool:
        """Turn one server message into an event. Returns True when the session is over."""
        event = msg.get("event")
        if event == "transcript.partial":
            self._emit("partial", text=str(msg.get("text") or ""), utterance=self._utt(msg))
        elif event == "transcript.final":
            text = str(msg.get("text") or "").strip()
            if text:
                self.finals.append(text)
            self._emit("final", text=text, utterance=self._utt(msg))
        elif event == "vad.speech_start":
            self._emit("speech_start", utterance=self._utt(msg))
        elif event == "vad.speech_end":
            self._emit("speech_end", utterance=self._utt(msg))
        elif event == "session.end":
            try:
                self.billed_audio_s += float(msg.get("audio_duration_s") or 0)
            except (TypeError, ValueError):
                pass
        elif event == "error":
            code = str(msg.get("code") or "error")
            is_fatal = bool(msg.get("is_fatal"))
            self._emit(
                "error", code=code, detail=str(msg.get("message") or "")[:200], fatal=is_fatal
            )
            return is_fatal and code in FATAL_CODES
        return False

    async def _reconnect(self) -> None:
        self._ws = None
        while self.reconnects < self.max_reconnects and not self._closing:
            self.reconnects += 1
            self._emit("reconnecting", detail=f"attempt {self.reconnects}")
            await asyncio.sleep(self.reconnect_delay_s * self.reconnects)
            try:
                await self._open(reconnected=True)
                return
            except Exception as exc:
                self._emit("error", code="stt_unavailable", detail=type(exc).__name__)
        if not self._closing:
            self._closing = True
            self._emit("error", code="stt_unavailable", detail="reconnect failed", fatal=True)
            for task in self._tasks:
                if task is not asyncio.current_task():
                    task.cancel()
            self._finish()
