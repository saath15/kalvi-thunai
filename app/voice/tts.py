"""Client for Sarvam text to speech (bulbul:v4-flash, ta-IN) with an on-disk clip cache.

Protocol (docs.sarvam.ai, text-to-speech HTTP stream, checked 27 Nov 2026):

  POST https://api.sarvam.ai/text-to-speech/stream
  headers  api-subscription-key: <key>, Content-Type: application/json
  body     {"text", "language_code", "model", "speaker", "output_audio_codec", "speech_sample_rate", "pace"}
  reply    raw audio bytes with chunked transfer (audio/pcm for linear16); errors are JSON.

bulbul:v4-flash allows 2500 characters on REST and the WebSocket (3500 on the HTTP stream); we
keep to 2500 and one sentence per call. Tamil personas listed for v4-flash: aravind_ta_ads,
aravind_ta_suspense, gokul_ta_narration, vijay_ta_narration.

Clips are cached as WAV under data/cache/tts/<sha256>.wav, keyed by model, speaker, rate, pace,
language and text. A cached clip plays even with no key, so prerendered lines survive outages.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import re
from pathlib import Path
from typing import AsyncIterator, Optional

import httpx

from .. import usage
from .audio import pcm_to_wav, read_wav, wav_data_offset
from .phrases import LATIN, TAMIL

TTS_STREAM_PATH = "/text-to-speech/stream"
MAX_CHARS = 2500
DEFAULT_MODEL = "bulbul:v3"
DEFAULT_SPEAKER = "ishita"  # conversational, speaks Tamil and Indian English
_TAMIL_LETTERS = re.compile(r"[\u0B80-\u0BFF]")
SAMPLE_RATE = 24000  # highest rate the streaming endpoint allows
CHUNK = 4800  # bytes per chunk sent on to the browser (100 ms at 24 kHz)
_SENTENCE_END = re.compile(r"(?<=[.!?।])\s+")


class TTSError(RuntimeError):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE_END.split(text.strip()) if s.strip()]


def check_line(text: str, *, allow_latin: bool = False) -> str:
    """Validate one TTS line: non-empty, at most 2500 characters, Tamil script only."""
    text = " ".join(text.split())
    if not text:
        raise TTSError("empty_text")
    if len(text) > MAX_CHARS:
        raise TTSError("too_long", f"{len(text)} characters, max {MAX_CHARS}")
    if not allow_latin:
        if LATIN.search(text):
            raise TTSError("not_tamil_script", "write English words in Tamil script")
        if not TAMIL.search(text):
            raise TTSError("not_tamil_script", "no Tamil script in the line")
    return text


def speech_language(sentence: str) -> str:
    """The language to read a sentence in, from its letters."""
    return "ta-IN" if _TAMIL_LETTERS.search(sentence) else "en-IN"


class SarvamTTS:
    def __init__(
        self,
        api_key: Optional[str],
        *,
        cache_dir: Path,
        base_url: str = "https://api.sarvam.ai",
        model: str = DEFAULT_MODEL,
        language_code: str = "ta-IN",
        speaker: str = DEFAULT_SPEAKER,
        sample_rate: int = SAMPLE_RATE,
        pace: float = 1.0,
        timeout_s: float = 15.0,
        transport: Optional[httpx.AsyncBaseTransport] = None,
        meter: Optional[usage.UsageMeter] = None,
        static_dir: Optional[Path] = None,
    ) -> None:
        self._meter = meter
        self.static_dir = static_dir  # committed read-only clips (data/clips): play with no key
        self._api_key = api_key or None
        self.cache_dir = cache_dir
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.language_code = language_code
        self.speaker = speaker
        self.sample_rate = sample_rate
        self.pace = pace
        self.timeout_s = timeout_s
        self._transport = transport
        self._client: Optional[httpx.AsyncClient] = None
        self._client_loop: Optional[asyncio.AbstractEventLoop] = None
        self.calls = 0  # provider calls made (cache hits do not count)

    def _http(self) -> httpx.AsyncClient:
        """One pooled client per instance: building a client (TLS context) costs ~0.5 s on
        some hosts, and keep-alive saves a TCP and TLS handshake on every sentence."""
        loop = asyncio.get_running_loop()
        client = self._client
        if client is None or client.is_closed or self._client_loop is not loop:
            client = httpx.AsyncClient(
                base_url=self.base_url, timeout=self.timeout_s, transport=self._transport
            )
            self._client, self._client_loop = client, loop
        return client

    async def warm(self) -> None:
        """Build the HTTP client in a worker thread (TLS setup can take ~0.7 s and would block
        the event loop), so the first spoken line does not pay for it."""
        if not self._api_key or (self._client is not None and not self._client.is_closed):
            return
        client = await asyncio.to_thread(
            httpx.AsyncClient, base_url=self.base_url, timeout=self.timeout_s, transport=self._transport
        )
        if self._client is None or self._client.is_closed:
            self._client, self._client_loop = client, asyncio.get_running_loop()
        else:
            await client.aclose()

    async def prewarm(self) -> None:
        """Open the connection before the first line, so it does not pay for the handshake."""
        await self.warm()
        if self._client is None:
            return
        try:
            await self._client.get("/", timeout=5)  # any answer will do: the socket stays open
        except Exception:  # noqa: BLE001 - only an optimisation
            pass

    async def aclose(self) -> None:
        client, self._client = self._client, None
        if client is not None and self._client_loop is asyncio.get_running_loop():
            await client.aclose()

    @property
    def meter(self) -> usage.UsageMeter:
        return self._meter or usage.get_meter()

    @property
    def available(self) -> bool:
        return self._api_key is not None

    def cache_key(self, text: str, language: Optional[str] = None) -> str:
        parts = [self.model, self.speaker, str(self.sample_rate), str(self.pace),
                 language or self.language_code, " ".join(text.split())]
        return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()

    def cache_path(self, text: str, language: Optional[str] = None) -> Path:
        return self.cache_dir / f"{self.cache_key(text, language)}.wav"

    def find_clip(self, text: str, language: Optional[str] = None) -> Optional[Path]:
        """The rendered clip for this exact line: the run-time cache first, then the committed clips."""
        name = f"{self.cache_key(text, language)}.wav"
        for folder in (self.cache_dir, self.static_dir):
            if folder is not None and (folder / name).exists():
                return folder / name
        return None

    def is_cached(self, text: str) -> bool:
        return self.find_clip(text) is not None

    async def stream(self, sentence: str, *, allow_latin: bool = False,
                     language: Optional[str] = None) -> AsyncIterator[bytes]:
        """Yield 16-bit PCM at self.sample_rate for one sentence, from cache or the provider.
        `language` (ta-IN, en-IN) overrides the default for this sentence."""
        text = check_line(sentence, allow_latin=allow_latin)
        if len(split_sentences(text)) > 1:
            raise TTSError("one_sentence_per_call", "split the text with split_sentences()")
        path = self.cache_path(text, language)
        found = self.find_clip(text, language)
        if found is not None:
            pcm, _rate = read_wav(found)
            for i in range(0, len(pcm), CHUNK):
                yield pcm[i : i + CHUNK]
            return
        if not self._api_key:
            raise TTSError("key_not_set", "key not set: SARVAM_API_KEY")
        if self.meter.over_budget:  # soft cap: cached clips still play, new speech does not
            raise TTSError("budget_exhausted", "Sarvam budget used up; only cached audio plays")
        body = {
            "text": text,
            "language_code": language or self.language_code,
            "model": self.model,
            "speaker": self.speaker,
            "output_audio_codec": "linear16",
            "speech_sample_rate": self.sample_rate,
            "pace": self.pace,
        }
        headers = {"api-subscription-key": self._api_key, "Content-Type": "application/json"}
        pcm = bytearray()
        head = bytearray()
        offset: Optional[int] = -1
        carry = b""
        complete = False
        self.calls += 1
        try:
            async with self._http().stream("POST", TTS_STREAM_PATH, json=body, headers=headers) as res:
                if res.status_code != 200:
                    detail = (await res.aread())[:200].decode("utf-8", "replace")
                    raise TTSError(f"http_{res.status_code}", detail)
                self.meter.record_tts(len(text), per_1k=3.0 if self.model.startswith("bulbul:v3") else None)
                async for part in res.aiter_bytes():
                    if offset == -1:  # strip a WAV header if the provider sends one
                        head.extend(part)
                        offset = wav_data_offset(bytes(head))
                        if offset == -1:
                            continue
                        part = bytes(head[offset or 0 :])
                    data = carry + part
                    cut = len(data) - (len(data) % 2)
                    data, carry = data[:cut], data[cut:]
                    if data:
                        pcm.extend(data)
                        yield data
                if offset == -1 and head:  # short body with no header
                    data = bytes(head)
                    cut = len(data) - (len(data) % 2)
                    pcm.extend(data[:cut])
                    yield data[:cut]
            complete = True
        except httpx.HTTPError as exc:
            raise TTSError("tts_unavailable", type(exc).__name__) from exc
        finally:
            if complete and pcm:
                self._write_cache(path, bytes(pcm))

    async def synth(self, sentence: str, *, allow_latin: bool = False) -> bytes:
        out = bytearray()
        async for chunk in self.stream(sentence, allow_latin=allow_latin):
            out.extend(chunk)
        return bytes(out)

    def _write_cache(self, path: Path, pcm: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_bytes(pcm_to_wav(pcm, self.sample_rate))
        os.replace(tmp, path)
