"""One browser voice session: relays STT captions, speaks lines over TTS, handles barge-in,
plays never-silent fillers and writes per-turn latency to logs/sessions.jsonl.

The message shapes are documented in docs/ws-protocol.md. The later state machine drives a
session through speak(), say_phrase(), think(), start_listening() and set_mode().
"""

from __future__ import annotations

import asyncio
import itertools
import time
from pathlib import Path
from typing import AsyncIterator, Any, Awaitable, Callable, Optional, TypeVar

from .. import provider
from ..config import ROOT, Settings
from ..telemetry import log_turn
from .never_silent import PauseFiller, ThinkingFiller
from .phrases import Phrase, PhrasesError, load_phrases
from .stt import RealtimeSTT, SttEvent
from .. import usage
from .tts import SarvamTTS, TTSError, speech_language, split_sentences

SendJson = Callable[[dict], Awaitable[None]]
SendBytes = Callable[[bytes], Awaitable[None]]
SttFactory = Callable[[list[str]], RealtimeSTT]
T = TypeVar("T")

KEY_NOT_SET = "key not set: SARVAM_API_KEY"
PROFILE_CHOICES = {
    "medium": {"tamil", "english"},
    "talk_language": {"tamil", "tanglish", "english", "hindi", "telugu", "malayalam", "kannada"},
}


def phrases_path(settings: Settings) -> Path:
    local = settings.data_dir / "phrases.json"
    return local if local.exists() else ROOT / "data" / "phrases.json"


def gemini_voice(settings: Settings) -> bool:
    """This socket passed the gate in app/provider.py and there is a Gemini key."""
    return provider.gemini_active() and bool(settings.gemini_api_key)


def default_tts(settings: Settings) -> Any:
    if gemini_voice(settings):  # the same voice as the open conversation, for every line
        from .gemini_tts import GeminiTTS

        return GeminiTTS(settings.gemini_api_key, cache_dir=settings.data_dir / "cache" / "tts",
                         static_dir=settings.data_dir / "clips", log_dir=settings.log_dir, tts_models=())
    return SarvamTTS(
        settings.sarvam_api_key,
        cache_dir=settings.data_dir / "cache" / "tts",
        static_dir=settings.data_dir / "clips",
        base_url=settings.sarvam_base_url,
        model=settings.tts_model,
        speaker=settings.tts_speaker,
        language_code=settings.language_code,
    )


class VoiceSession:
    def __init__(
        self,
        send_json: SendJson,
        send_bytes: SendBytes,
        settings: Settings,
        *,
        stt_factory: Optional[SttFactory] = None,
        tts: Optional[SarvamTTS] = None,
        clock: Callable[[], float] = time.monotonic,
        tick_s: float = 0.1,
    ) -> None:
        self._send_json = send_json
        self._send_bytes = send_bytes
        self.settings = settings
        self.clock = clock
        self.silence_ms: Optional[int] = None  # open conversation waits longer than a yes or no
        self.tick_s = tick_s
        # Decided once per socket by the gate in app/provider.py (set before the session is built).
        self.gemini = gemini_voice(settings)
        self.tts = tts or default_tts(settings)
        self._stt_factory = stt_factory or self._default_stt
        try:
            self.phrases: dict[str, Phrase] = load_phrases(phrases_path(settings))
        except PhrasesError:
            self.phrases = {}
        self.stt: Optional[RealtimeSTT] = None
        self._pump: Optional[asyncio.Task] = None
        self._speak_task: Optional[asyncio.Task] = None
        self._ticker: Optional[asyncio.Task] = None
        self._ids = itertools.count(1)
        self.speaking_id: Optional[str] = None
        self.mode = "answer"  # "teach" turns on the pause fillers
        self.pause = PauseFiller()
        self._speech_end_at: Optional[float] = None
        self._speech_end_src = ""
        self._partials = 0
        self.profile: dict[str, Any] = {}
        # Lesson glue (app/brain): sinks that see captions, VAD edges, barge-in and playback,
        # and per-line timing so a lesson knows when the browser has finished playing a line.
        self._ahead: Any = None  # the second reading voice (story read-ahead)
        self.sinks: list[Callable[[dict], None]] = []
        self.lines: dict[str, dict[str, Any]] = {}

    # ---- helpers ---------------------------------------------------------------------------
    @property
    def has_key(self) -> bool:
        return self.gemini or self.settings.sarvam_api_key is not None

    def capabilities(self) -> dict:
        return {"stt": self.has_key, "tts": self.has_key, "phrases": len(self.phrases)}

    def _default_stt(self, keyterms: list[str]) -> Any:
        s = self.settings
        if self.gemini:  # Gemini Live input transcription; nothing it says back is ever played
            from .gemini_stt import GeminiSTT

            return GeminiSTT(s.gemini_api_key or "", silence_ms=self.silence_ms or s.stt_silence_ms)
        return RealtimeSTT(
            s.sarvam_api_key or "",
            base_url=s.sarvam_base_url,
            model=s.stt_model,
            mode=s.stt_mode,
            language_code=s.language_code,
            keyterms=keyterms,
            stream_type=s.stt_stream_type,
            extra_query={"silence_duration_ms": str(self.silence_ms or s.stt_silence_ms),
                         "min_speech_duration_ms": str(s.stt_min_speech_ms)},
        )

    def _log(self, **fields: Any) -> None:
        try:
            log_turn(self.settings.log_dir, **fields)
        except OSError:
            pass

    def warm(self) -> None:
        """Start warming the TTS client in the background (call once the socket is open)."""
        if self.has_key:
            self._warm_task = asyncio.create_task(self.tts.warm())

    def set_profile(self, raw: Any) -> dict[str, Any]:
        """Keep the student's profile for spoken lines (name, class, medium, talk language).

        Only known fields are kept, trimmed and capped. It lives in memory for this socket and
        is never written to the latency log.
        """
        if not isinstance(raw, dict):
            return self.profile
        clean: dict[str, Any] = {}
        name = raw.get("display_name")
        if isinstance(name, str) and name.strip():
            clean["display_name"] = " ".join(name.split())[:40]
        cls = raw.get("class")
        if isinstance(cls, str) and cls.strip().isdigit():
            cls = int(cls.strip())
        if isinstance(cls, int) and not isinstance(cls, bool) and 6 <= cls <= 10:
            clean["class"] = cls
        for key, allowed in PROFILE_CHOICES.items():
            value = raw.get(key)
            if isinstance(value, str) and value.strip().lower() in allowed:
                clean[key] = value.strip().lower()
        self.profile = clean
        return clean

    async def _error(self, feature: str, code: str, detail: str = "") -> None:
        await self._send_json({"type": "error", "feature": feature, "code": code, "detail": detail})

    # ---- listening -------------------------------------------------------------------------
    async def start_listening(self, keyterms: list[str], mode: str = "answer") -> bool:
        self.set_mode(mode)
        if self.stt is not None:
            await self._send_json({"type": "stt.ready", "reconnected": False})
            return True
        if not self.has_key:
            await self._error("stt", "key_not_set", KEY_NOT_SET)
            return False
        if not self.gemini and usage.get_meter().over_budget:
            await self._error("stt", "budget_exhausted", "Sarvam budget used up")
            return False
        try:
            stt = self._stt_factory(keyterms)
            await asyncio.wait_for(stt.start(), timeout=10)
        except Exception as exc:
            if self.gemini:  # never the provider's words, and one calm code
                await self._error("stt", "voice_resting")
            else:
                await self._error("stt", "stt_unavailable", type(exc).__name__)
            return False
        self.stt = stt
        self._pump = asyncio.create_task(self._pump_events(stt))
        self._ensure_ticker()
        return True

    async def stop_listening(self) -> None:
        stt, self.stt = self.stt, None
        if stt is not None:
            await stt.close()
            if self._pump is not None:
                try:
                    await asyncio.wait_for(self._pump, timeout=3)
                except Exception:
                    self._pump.cancel()
            self._pump = None

    async def handle_audio(self, pcm: bytes) -> None:
        if self.stt is not None:
            await self.stt.send_audio(pcm)

    def set_mode(self, mode: str) -> None:
        if mode not in ("answer", "teach"):
            mode = "answer"
        if mode != self.mode:
            self.pause.reset()
        self.mode = mode

    def add_sink(self, sink: Callable[[dict], None]) -> None:
        self.sinks.append(sink)

    def remove_sink(self, sink: Callable[[dict], None]) -> None:
        if sink in self.sinks:
            self.sinks.remove(sink)

    def _notify(self, event: dict) -> None:
        for sink in list(self.sinks):
            try:
                sink(event)
            except Exception:
                pass

    def playback(self, event: str, speech_id: Optional[str]) -> None:
        if event == "ended" and speech_id == self.speaking_id:
            self.speaking_id = None
        self._notify({"type": "playback", "event": event, "id": speech_id})

    def client_vad(self, event: str) -> None:
        now = self.clock()
        if event in ("speech_start", "speech_end"):
            self._notify({"type": "vad", "event": event, "source": "client"})
        if event == "speech_start":
            self.pause.speech_started(now)
            self._speech_end_at = None
        elif event == "speech_end":
            self.pause.speech_ended(now)
            self._speech_end_at = now
            self._speech_end_src = "browser_vad"

    async def _pump_events(self, stt: RealtimeSTT) -> None:
        async for ev in stt.events():
            await self._relay(ev)

    async def _relay(self, ev: SttEvent) -> None:
        if ev.kind == "ready":
            await self._send_json({"type": "stt.ready", "reconnected": ev.reconnected})
        elif ev.kind in ("speech_start", "speech_end"):
            if ev.kind == "speech_end" and self._speech_end_at is None:
                self._speech_end_at = ev.at
                self._speech_end_src = "stt_vad"
            await self._send_json(
                {"type": "vad", "source": "stt", "event": ev.kind, "utterance": ev.utterance}
            )
            self._notify({"type": "vad", "event": ev.kind, "source": "stt"})
        elif ev.kind == "partial":
            self._partials += 1
            await self._send_json(
                {"type": "caption", "kind": "partial", "text": ev.text, "utterance": ev.utterance}
            )
            self._notify({"type": "partial", "text": ev.text})
        elif ev.kind == "final":
            final_ms = None
            if self._speech_end_at is not None:
                final_ms = round((ev.at - self._speech_end_at) * 1000)
            await self._send_json(
                {
                    "type": "caption",
                    "kind": "final",
                    "text": ev.text,
                    "utterance": ev.utterance,
                    "transcript": self.stt.transcript if self.stt else ev.text,
                }
            )
            self._log(
                event="stt_final",
                utterance=ev.utterance,
                words=len(ev.text.split()),
                partials=self._partials,
                speech_end_to_final_ms=final_ms,
                speech_end_source=self._speech_end_src or None,
            )
            self._partials = 0
            self._speech_end_at = None
            self._notify({"type": "final", "text": ev.text})
        elif ev.kind == "reconnecting":
            await self._send_json({"type": "stt.reconnecting", "detail": ev.detail})
            self._log(event="stt_reconnect", detail=ev.detail)
        elif ev.kind == "error":
            await self._send_json(
                {"type": "error", "feature": "stt", "code": ev.code, "detail": ev.detail,
                 "fatal": ev.fatal}
            )
        elif ev.kind == "closed":
            await self._send_json({"type": "stt.closed"})
            self._notify({"type": "stt_closed"})

    # ---- speaking --------------------------------------------------------------------------
    async def speak(self, text: str, *, phrase_id: Optional[str] = None,
                    allow_latin: bool = False) -> str:
        """Start speaking `text` (one TTS call per sentence). Cancels anything already playing.

        allow_latin lets book text and names with English words in Latin script through."""
        await self.stop_speaking("replaced")
        speech_id = f"s{next(self._ids)}"
        self.speaking_id = speech_id
        self.lines[speech_id] = {"started": self.clock(), "audio_ms": 0, "chars": len(text),
                                 "failed": False}
        if len(self.lines) > 64:
            for old in list(self.lines)[:-32]:
                self.lines.pop(old, None)
        self._speak_task = asyncio.create_task(self._speak(speech_id, text, phrase_id, allow_latin))
        return speech_id

    def _read_ahead(self, sentences: list[str], allow_latin: bool) -> tuple[list, "asyncio.Task"]:
        """Read the later sentences of a story with a second reading voice while the first one
        plays: the Live voice reads about as fast as it is heard, so without a head start there
        is a pause before every sentence."""
        if self._ahead is None:
            self._ahead = default_tts(self.settings)
        voice = self._ahead
        if hasattr(self.tts, "voice"):
            voice.voice = self.tts.voice
        voice.charge = getattr(self.tts, "charge", None)
        voice.pace = getattr(self.tts, "pace", 1.0)
        queues: list[asyncio.Queue] = [asyncio.Queue() for _ in sentences]

        async def produce() -> None:
            for queue, sentence in zip(queues, sentences):
                try:
                    async for chunk in voice.stream(sentence, allow_latin=allow_latin,
                                                    language=speech_language(sentence)):
                        queue.put_nowait(chunk)
                    queue.put_nowait(None)
                except TTSError as exc:
                    queue.put_nowait(exc)
                except Exception:  # noqa: BLE001 - the waiting line must always hear back
                    queue.put_nowait(TTSError("voice_resting"))

        return queues, asyncio.create_task(produce())

    @staticmethod
    async def _drain(queue: "asyncio.Queue") -> AsyncIterator[bytes]:
        while True:
            item = await queue.get()
            if item is None:
                return
            if isinstance(item, Exception):
                raise item
            yield item

    async def speak_parts(self, parts: list[str], *, allow_latin: bool = False) -> str:
        """Several story sentences as ONE line: their audio is queued back to back, and part_now()
        says which of the given parts is being heard."""
        pieces = [(i, s) for i, part in enumerate(parts) for s in split_sentences(part)]
        speech_id = await self.speak(" ".join(parts), allow_latin=allow_latin)
        self.lines[speech_id]["pieces"] = pieces  # read by _speak, which has not run yet
        self.lines[speech_id]["marks"] = []
        return speech_id

    def part_now(self, speech_id: Optional[str]) -> int:
        """The part (index into speak_parts) the browser is playing now, by the audio sent."""
        line = self.lines.get(speech_id or "")
        if not line:
            return 0
        now, current = self.clock(), 0
        for part, at in line.get("marks", []):
            if at <= now:
                current = part
        return current

    def line_busy(self, speech_id: Optional[str], grace_s: float = 0.4) -> bool:
        """True while a line is still streaming or (estimated) still playing in the browser.

        The browser's playback "ended" clears speaking_id at once; without it the estimate is
        the audio length sent, or a reading time for captions only (TTS down)."""
        if speech_id is None or speech_id != self.speaking_id:
            return False
        if self._speak_task is not None and not self._speak_task.done():
            return True
        line = self.lines.get(speech_id)
        if line is None:
            return False
        if "ends" in line:
            return self.clock() < line["ends"] + grace_s
        if line["audio_ms"] > 0:
            length = line["audio_ms"] / 1000.0
        else:
            length = min(12.0, 0.06 * line["chars"])  # captions only: time to read the line
        return self.clock() < line["started"] + length + grace_s

    async def say_phrase(self, phrase_id: str, values: Optional[dict] = None,
                         allow_latin: bool = False, language: Optional[str] = None) -> Optional[str]:
        phrase = self.phrases.get(phrase_id)
        if phrase is None:
            await self._error("tts", "unknown_phrase", phrase_id)
            return None
        if language is None and self.gemini:  # the Gemini voice reads every talk language
            language = (self.profile or {}).get("talk_language")
        try:
            text = phrase.fill(language, **{k: str(v) for k, v in (values or {}).items()})
            if language and language != "tamil":
                allow_latin = True
        except PhrasesError:
            await self._error("tts", "bad_phrase_values", phrase_id)
            return None
        return await self.speak(text, phrase_id=phrase_id, allow_latin=allow_latin)

    async def wait_speaking(self) -> None:
        task = self._speak_task
        if task is not None:
            try:
                await asyncio.shield(task)
            except (asyncio.CancelledError, Exception):
                pass

    async def stop_speaking(self, reason: str) -> bool:
        task, speech_id = self._speak_task, self.speaking_id
        self._speak_task = None
        if task is None or task.done():
            return False
        task.cancel()
        try:
            await task
        except (asyncio.CancelledError, Exception):
            pass
        await self._send_json({"type": "tts.stopped", "id": speech_id, "reason": reason})
        return True

    async def cut(self) -> None:
        """Stop the current line for the lesson (stream and browser playback)."""
        sid = self.speaking_id
        streaming = await self.stop_speaking("replaced")
        if not streaming and sid is not None:
            await self._send_json({"type": "tts.stopped", "id": sid, "reason": "replaced"})
        self.speaking_id = None

    async def barge_in(self, client_stop_ms: Optional[float] = None) -> None:
        t0 = self.clock()
        stopped = await self.stop_speaking("barge_in")
        self.speaking_id = None
        self._notify({"type": "barge_in"})
        self._log(
            event="barge_in",
            client_stop_ms=client_stop_ms,
            server_cancel_ms=round((self.clock() - t0) * 1000, 1),
            server_was_streaming=stopped,
        )

    async def _speak(self, speech_id: str, text: str, phrase_id: Optional[str],
                     allow_latin: bool = False) -> None:
        pieces = self.lines.get(speech_id, {}).get("pieces")
        sentences = [s for _part, s in pieces] if pieces else split_sentences(text)
        await self._send_json(
            {"type": "caption", "kind": "app", "text": text, "phrase": phrase_id, "id": speech_id}
        )
        feeds, reader = None, None
        if pieces and len(sentences) > 1 and self.gemini:
            feeds, reader = self._read_ahead(sentences[1:], allow_latin)
        try:
            await self._speak_each(speech_id, sentences, pieces, feeds, phrase_id, allow_latin)
        finally:
            if reader is not None and not reader.done():
                reader.cancel()

    async def _speak_each(self, speech_id: str, sentences: list[str], pieces: Any, feeds: Any,
                          phrase_id: Optional[str], allow_latin: bool) -> None:
        for seq, sentence in enumerate(sentences):
            t0 = self.clock()
            cached = self.tts.is_cached(sentence)
            first_ms: Optional[float] = None
            size = 0
            await self._send_json(
                {"type": "tts.start", "id": speech_id, "seq": seq, "last": seq == len(sentences) - 1,
                 "sample_rate": self.tts.sample_rate, "text": sentence, "cached": cached}
            )
            try:
                source = self._drain(feeds[seq - 1]) if feeds and seq else \
                    self.tts.stream(sentence, allow_latin=allow_latin, language=speech_language(sentence))
                async for chunk in source:
                    if first_ms is None:
                        first_ms = round((self.clock() - t0) * 1000, 1)
                        if pieces and speech_id in self.lines:  # when the browser will start this one
                            at = max(self.clock(), self.lines[speech_id].get("at_end", 0.0))
                            self.lines[speech_id]["at_start"] = at
                            self.lines[speech_id]["marks"].append((pieces[seq][0], at))
                    size += len(chunk)
                    await self._send_bytes(chunk)
            except TTSError as exc:
                await self._send_json({"type": "tts.end", "id": speech_id, "seq": seq, "last": True,
                                       "ok": False})
                await self._error("tts", exc.code, exc.detail)
                self._log(event="tts", phrase=phrase_id, ok=False, code=exc.code, cached=cached)
                if speech_id in self.lines:
                    self.lines[speech_id]["failed"] = True
                return
            total_ms = round((self.clock() - t0) * 1000, 1)
            audio_ms = round(size / 2 / self.tts.sample_rate * 1000)
            if speech_id in self.lines:
                self.lines[speech_id]["audio_ms"] += audio_ms
                if pieces:
                    line = self.lines[speech_id]
                    line["at_end"] = line.get("at_start", self.clock()) + audio_ms / 1000.0
                    if seq == len(sentences) - 1:
                        line["ends"] = line["at_end"]
            await self._send_json(
                {"type": "tts.end", "id": speech_id, "seq": seq, "last": seq == len(sentences) - 1,
                 "ok": True,
                 "first_audio_ms": first_ms, "total_ms": total_ms, "audio_ms": audio_ms}
            )
            self._log(event="tts", phrase=phrase_id, ok=True, cached=cached, chars=len(sentence),
                      first_audio_ms=first_ms, total_ms=total_ms, audio_ms=audio_ms)

    async def speak_stream(self, sentences: AsyncIterator[str], *, voice: Any = None,
                           language_for: Optional[Callable[[str], str]] = None) -> str:
        """One line whose sentences are still being written: each is spoken as soon as it arrives."""
        await self.stop_speaking("replaced")
        speech_id = f"s{next(self._ids)}"
        self.speaking_id = speech_id
        self.lines[speech_id] = {"started": self.clock(), "audio_ms": 0, "chars": 0, "failed": False}
        self._speak_task = asyncio.create_task(
            self._speak_many(speech_id, sentences, voice or self.tts, language_for))
        return speech_id

    async def _speak_many(self, speech_id: str, sentences: AsyncIterator[str], voice: Any,
                          language_for: Optional[Callable[[str], str]]) -> None:
        said, seq = "", 0
        async for sentence in sentences:
            said = f"{said} {sentence}".strip()
            line = self.lines.get(speech_id, {})
            line["chars"] = len(said)
            await self._send_json({"type": "caption", "kind": "app", "text": said, "phrase": None,
                                   "id": speech_id})
            await self._send_json({"type": "tts.start", "id": speech_id, "seq": seq, "last": False,
                                   "sample_rate": voice.sample_rate, "text": sentence, "cached": False})
            size = 0
            try:
                extra = {"language": language_for(sentence)} if language_for else {}
                async for chunk in voice.stream(sentence, allow_latin=True, **extra):
                    if "first_audio_at" not in line:
                        line["first_audio_at"] = self.clock()
                    size += len(chunk)
                    await self._send_bytes(chunk)
            except TTSError as exc:
                line["failed"] = True
                await self._error("tts", exc.code, exc.detail)
                self._log(event="tts", ok=False, code=exc.code)
                break
            line["audio_ms"] = line.get("audio_ms", 0) + round(size / 2 / voice.sample_rate * 1000)
            await self._send_json({"type": "tts.end", "id": speech_id, "seq": seq, "last": False, "ok": True})
            seq += 1
        await self._send_json({"type": "tts.end", "id": speech_id, "seq": seq, "last": True, "ok": True})

    async def show_thinking(self) -> None:
        """Waiting is shown on screen (the orb and the typing dots), never spoken."""
        await self._send_json({"type": "orb", "state": "thinking"})

    async def tts_prewarm(self) -> None:
        prewarm = getattr(self.tts, "prewarm", None)
        if prewarm is not None:
            await prewarm()

    # ---- never silent ----------------------------------------------------------------------
    async def think(self, work: Awaitable[T], *, phrase_id: str = "thinking") -> T:
        """Await `work`; play the filler within 1 s and repeat it if the result takes over 4 s."""
        filler = ThinkingFiller()
        t0 = self.clock()
        filler.start(t0)
        await self._send_json({"type": "orb", "state": "thinking"})
        task = asyncio.ensure_future(work)
        fillers = 0
        first_filler_ms = None
        try:
            while not task.done():
                due = filler.poll(self.clock()) and phrase_id in self.phrases
                if due and not self.line_busy(self.speaking_id):
                    fillers += 1
                    if first_filler_ms is None:
                        first_filler_ms = round((self.clock() - t0) * 1000, 1)
                    await self.say_phrase(phrase_id)
                await asyncio.wait({task}, timeout=self.tick_s)
            return task.result()
        finally:
            filler.done()
            if not task.done():
                task.cancel()
            self._log(event="think", result_ms=round((self.clock() - t0) * 1000, 1),
                      fillers=fillers, first_filler_ms=first_filler_ms)

    def _ensure_ticker(self) -> None:
        if self._ticker is None or self._ticker.done():
            self._ticker = asyncio.create_task(self._tick())

    async def _tick(self) -> None:
        while True:
            await asyncio.sleep(self.tick_s)
            if self.mode != "teach" or self.line_busy(self.speaking_id):
                continue  # never a filler over a line that is still being streamed or heard
            phrase = self.pause.poll(self.clock())
            if phrase and phrase in self.phrases:
                await self.say_phrase(phrase)
                self._log(event="pause_filler", phrase=phrase)

    async def close(self) -> None:
        if self._ticker is not None:
            self._ticker.cancel()
        task = self._speak_task
        self._speak_task = None
        if task is not None:
            task.cancel()
        try:
            await self.stop_listening()
        except Exception:
            pass
        try:
            await self.tts.aclose()
            if self._ahead is not None:
                await self._ahead.aclose()
        except Exception:
            pass
