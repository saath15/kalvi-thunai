"""Open conversation on the Sarvam path: the student says anything, Thunai answers out loud.

Speech to text finals (app/voice/session.py) go to the language model with the persona, the last
turns and the matching textbook passages; the reply is streamed and spoken sentence by sentence as
it arrives. A short cached hello plays the moment talking starts, then a personal greeting. Waiting is
shown on screen only (no spoken fillers). The model is started on a partial transcript that has
stopped changing, and reused if the final words match. New words from the student cancel whatever
is being said. Timings (never the words) are logged per turn.
"""

from __future__ import annotations

import asyncio
import logging
import re
import threading
import time
from typing import Any, AsyncIterator, Callable, Iterator, Optional

from rapidfuzz import fuzz

from .. import provider
from ..book import llm
from ..security.leakguard import get_guard
from ..security.policy import fence
from ..security.sanitize import clean_text, strip_pii
from ..telemetry import log_turn
from ..history.memory import TalkMemory, book_nodes
from .tools import Tools
from ..brain.language import Intent, LanguageState, read_intent, setting_reader, setting_writer
from .persona import system_instruction
from .tts import speech_language

log = logging.getLogger("kt.talk")

MERGE_S = 0.25  # finals this close together are one turn (the 700 ms silence already ended the speech)
STABLE_PARTIAL_S = 0.4  # words unchanged this long: start thinking before the final arrives
SAME_WORDS = 88  # how alike the final must be (0-100) to keep that head start
HISTORY = 12  # messages sent in full: the last 6 turns
MIN_SENTENCE = 12
MIN_OPENING = 6  # "Seri, paaru." may be spoken at once
SILENCE_MS = 700
_SENTENCE = re.compile(r"(.+?(?:[.!?।]+(?=\s|$)|\n))\s*", re.S)
_TAMIL = re.compile(r"[஀-௿]")
_LATIN = re.compile(r"[A-Za-z]")
_BLOCK_NAME = re.compile(r"(?<![A-Za-z])DATA(?![A-Za-z])")
FALLBACK = {"english": "Sorry, I lost that for a moment. Say it once more?",
            "tamil": "ஒரு நிமிஷம் தடங்கல் ஆச்சு. இன்னொரு தடவை சொல்லு?"}
LIMIT_LINE = {"english": "That is a lot of talking for one day. Let us carry on tomorrow!",
              "tamil": "இன்னைக்கு நிறைய பேசியாச்சு. நாளைக்கு தொடரலாம்!"}


def mix_of(text: str) -> str:
    """Which language mix the student just used, from the letters."""
    tamil, latin = len(_TAMIL.findall(text)), len(_LATIN.findall(text))
    share = tamil / max(1, tamil + latin)
    if share > 0.75:
        return "Tamil"
    if share > 0.1:
        return "Tanglish (Tamil with English words)"
    return "English, or Tanglish typed in English letters: mirror exactly what they did"


def take_sentences(buffer: str, *, opening: bool = False) -> tuple[list[str], str]:
    """Complete sentences at the start of `buffer`, and what is left over. Very short pieces
    ("Oh!") are joined to the next sentence so each spoken call sounds natural. The opening of a
    reply is cut as soon as a first clause of three words or more ends, so sound starts sooner."""
    if opening:
        for mark in re.finditer(r"[,?!](?=\s)", buffer):
            if len(buffer[:mark.end()].split()) >= 3:
                full = _SENTENCE.match(buffer)
                if full is None or mark.end() <= full.end(1):
                    return [buffer[:mark.end()].strip()], buffer[mark.end():].lstrip()
                break
    ready: list[str] = []
    carry = ""
    pos = 0
    for match in _SENTENCE.finditer(buffer):
        if match.start() != pos:
            break
        carry = f"{carry} {match.group(1).strip()}".strip()
        pos = match.end()
        if len(carry) >= (MIN_OPENING if opening and not ready else MIN_SENTENCE):
            ready.append(carry)
            carry = ""
    rest = buffer[pos:]
    return ready, f"{carry} {rest}".strip() if carry else rest


_PIN_TAG = re.compile(r"^\s*<pin:(tamil|english|tanglish|release)>\s*", re.I)
PIN_RULE = ("If they ask you to speak only one language from now on, or to go back to normal, start your "
            "reply with exactly one tag: <pin:english>, <pin:tamil>, <pin:tanglish> or <pin:release>. "
            "Never use the tag otherwise; it is removed before you are heard.")


def strip_pin(text: str) -> tuple[str, Optional[str]]:
    """The typed language pin at the start of a reply, and the reply without it."""
    m = _PIN_TAG.match(text)
    if not m:
        return text, None
    return text[m.end():], m.group(1).lower()


def same_words(a: str, b: str) -> bool:
    def plain(text: str) -> str:
        return " ".join(re.sub(r"[^\w\u0B80-\u0BFF ]", " ", text.casefold()).split())

    return fuzz.ratio(plain(a), plain(b)) >= SAME_WORDS


class _Pull:
    """One streaming model call running on its own thread; pieces wait in a queue until read."""

    def __init__(self, stream: Callable[..., Iterator[tuple[str, str]]], messages: list[dict]) -> None:
        loop = asyncio.get_running_loop()
        self.queue: asyncio.Queue = asyncio.Queue()
        self.cancel = threading.Event()

        def put(item: Any) -> None:
            try:
                loop.call_soon_threadsafe(self.queue.put_nowait, item)
            except RuntimeError:  # the loop has closed: nobody is listening
                self.cancel.set()

        def work() -> None:
            try:
                for _provider, piece in stream(messages, max_tokens=140, temperature=0.6, timeout=20):
                    if self.cancel.is_set():
                        break
                    put(piece)
                put(None)
            except Exception as exc:  # noqa: BLE001
                put(exc)

        provider.start_thread(work, name="talk-llm")  # keeps this socket's provider decision


class Talk:
    def __init__(self, session: Any, settings: Any, profile: Any, *,
                 stream: Optional[Callable[..., Iterator[tuple[str, str]]]] = None,
                 tools: Optional[Tools] = None,
                 allow: Optional[Callable[[], bool]] = None, clock: Callable[[], float] = time.monotonic,
                 merge_s: float = MERGE_S, stable_s: float = STABLE_PARTIAL_S,
                 language: Optional[LanguageState] = None,
                 intent: Optional[Callable[[str], Intent]] = None) -> None:
        self.session, self.settings, self.profile = session, settings, profile
        self._stream = stream or llm.stream
        self.tools = tools or Tools(settings, profile)
        self.memory = TalkMemory(settings, profile)  # history: brief in, turns out
        self.allow = allow or (lambda: True)
        self.clock, self.merge_s, self.stable_s = clock, merge_s, stable_s
        self._guess: Optional[tuple[str, _Pull]] = None  # a head start on a settled partial
        self._guessing: Optional[asyncio.Task] = None
        self._partial = ""
        self.history: list[dict] = []
        self.greeted = False
        self.heard_hello = False  # the page already played the recorded hello
        self.active = False
        self._pending: list[str] = []
        self._heard_at = 0.0
        self._merge: Optional[asyncio.Task] = None
        self._reply: Optional[asyncio.Task] = None
        self._cancel = threading.Event()
        self._brief, self._passages = "", []
        # L1: reply in the language of the last utterance; pins come from a typed LLM intent;
        # Settings changes are read fresh each turn.
        self.lang = language or LanguageState(
            setting=setting_reader(settings, getattr(profile, "id", None)),
            save=setting_writer(settings, getattr(profile, "id", None)))
        # A separate intent call is optional (tests, evals); by default the reply model itself
        # marks a language request with a typed tag at the start of its reply (no extra call).
        self._intent = intent
        self._pin_seen: Optional[str] = None

    def _profile_now(self) -> Any:
        """The profile with the reply language of this turn (persona reads talk_language)."""
        from types import SimpleNamespace

        fields = dict(vars(self.profile)) if hasattr(self.profile, "__dict__") else {}
        fields["talk_language"] = self.lang.target()
        return SimpleNamespace(**fields)

    # ---- life cycle ------------------------------------------------------------------------
    def start(self) -> None:
        if self.active:
            return
        self.active = True
        self.session.add_sink(self._on_event)
        self._warm = [asyncio.create_task(asyncio.to_thread(llm.prewarm)),
                      asyncio.create_task(self.session.tts_prewarm())]
        if not self.greeted:
            self.greeted = True
            self._reply = asyncio.create_task(self._greet())

    async def stop(self) -> None:
        if not self.active:
            return
        self.active = False
        self.session.remove_sink(self._on_event)
        if self._merge is not None:
            self._merge.cancel()
        self._pending.clear()
        self._drop_guess()
        await self._cancel_reply()
        self.memory.close()

    def _drop_guess(self) -> None:
        if self._guessing is not None:
            self._guessing.cancel()
        guess, self._guess = self._guess, None
        if guess is not None:
            guess[1].cancel.set()

    async def _cancel_reply(self) -> None:
        self._cancel.set()
        task, self._reply = self._reply, None
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):  # noqa: B014
                pass

    # ---- events from the session -----------------------------------------------------------
    def _on_event(self, event: dict) -> None:
        kind = event.get("type")
        if kind == "barge_in":
            self._cancel.set()
            if self._reply is not None:
                self._reply.cancel()
        elif kind == "partial":
            text = clean_text(event.get("text", ""), 600)
            if len(text.split()) < 2 or self.session.line_busy(self.session.speaking_id) or self._pending:
                return
            if text == self._partial and self._guessing is not None:
                return  # the same words again: the wait keeps counting
            self._partial = text
            if self._guessing is not None:
                self._guessing.cancel()
            self._guessing = asyncio.create_task(self._head_start(text))
        elif kind == "final":
            text = clean_text(event.get("text", ""), 600)
            if not text:
                return
            if self.session.line_busy(self.session.speaking_id) and not self._pending:
                return  # heard while talking and not an interruption: most likely our own voice
            if self._guessing is not None:
                self._guessing.cancel()
            self._pending.append(text)
            self._heard_at = self.clock()
            if self._merge is not None:
                self._merge.cancel()
            self._merge = asyncio.create_task(self._after_pause())

    async def _head_start(self, text: str) -> None:
        """The words have stopped changing: ask the model now, speak only if the final agrees."""
        await asyncio.sleep(self.stable_s)
        if self._guess is not None and same_words(self._guess[0], text):
            return
        passages, topics = await asyncio.to_thread(self._context, text)
        if self._guess is not None:
            self._guess[1].cancel.set()
        self._guess = (text, _Pull(self._stream, self._messages(text, passages, topics)))

    async def _after_pause(self) -> None:
        await asyncio.sleep(self.merge_s)
        text, heard_at = " ".join(self._pending), self._heard_at
        self._pending.clear()
        await self._cancel_reply()
        await self.session.stop_speaking("replaced")
        self._reply = asyncio.create_task(self.respond(text, heard_at))

    # ---- replies ---------------------------------------------------------------------------
    async def _greet(self) -> None:
        try:
            if not self.heard_hello:
                await self.session.say_phrase("hello")  # cached: sounds at once
            language = self.lang.target()
            ask = ("(They just opened the app and tapped to talk. Greet them by first name in one short, "
                   "friendly sentence and invite them to say anything. Mention something they studied only if "
                   f"it is listed; never remark on what they have not done. Speak {language}.)")
            await self.respond(ask, self.clock(), remember_user=False, wait_for_line=True)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - the greeting must never break the conversation
            log.warning("greeting failed", exc_info=True)

    def _messages(self, text: str, passages: list[dict], topics: list[str], spoken: bool = True) -> list[dict]:
        book_map = getattr(self.tools, "book_map", str)()
        system = system_instruction(self._profile_now(), topics, tools=False, book_map=book_map) + "\n- " + PIN_RULE
        earlier = [m["content"][:50] for m in self.history[:-HISTORY] if m["role"] == "user"][-4:]
        if earlier:
            system += "\nEarlier in this chat they said: " + " / ".join(earlier)
        if self._brief:
            system += ("\nWhat you remember from earlier sessions is in the MEMORY block (data). "
                       "Use it for questions about what they studied before; never say you do not "
                       "remember.\n" + fence("memory", self._brief))
        parts = []
        if passages:
            book = "\n".join(f"(class {p['class']}, page {p['page']}) {p['text'][:400]}" for p in passages[:1])
            parts.append(fence("textbook", book))
        hint = f"({self.lang.instruction()})\n" if spoken else ""
        parts.append(hint + text)
        return [{"role": "system", "content": system}, *self.history[-HISTORY:],
                {"role": "user", "content": "\n\n".join(parts)}]

    async def _sentences(self, pull: _Pull, marks: dict) -> AsyncIterator[str]:
        """The model's reply, sentence by sentence, as it streams in."""
        buffer, spoken = "", 0
        while True:
            item = await pull.queue.get()
            if isinstance(item, Exception):
                raise item
            if item is None:
                break
            marks.setdefault("llm_first", self.clock())
            buffer += item
            if spoken == 0 and not marks.get("tag_done"):
                if len(buffer) < 16 and buffer.lstrip().startswith("<") and ">" not in buffer:
                    continue  # a pin tag may still be arriving
                buffer, pin = strip_pin(buffer)
                marks["tag_done"] = True
                if pin:
                    self._pin_seen = pin
            ready, buffer = take_sentences(buffer, opening=spoken == 0)
            for sentence in ready:
                spoken += 1
                yield sentence
        if buffer.strip():
            yield buffer.strip()

    async def respond(self, text: str, heard_at: float, *, remember_user: bool = True,
                      wait_for_line: bool = False) -> str:
        self._cancel = threading.Event()
        intent_task = None
        self._pin_seen = None
        if remember_user:
            self.lang.heard(text)  # mirror at once from the letters
            if self._intent is not None:
                intent_task = asyncio.ensure_future(asyncio.to_thread(self._intent, text))
        language = self.lang.phrase_language()
        guess, self._guess = (self._guess if remember_user else None), (None if remember_user else self._guess)
        if not self.allow():
            if guess is not None:
                guess[1].cancel.set()
            await self.session.speak(LIMIT_LINE[language], allow_latin=True)
            return ""
        if remember_user:
            await self.session.show_thinking()  # waiting is shown, never spoken
        marks: dict = {}
        said: list[str] = []
        head_start = guess is not None and same_words(guess[0], text)
        if head_start:
            pull = guess[1]
        else:
            if guess is not None:
                guess[1].cancel.set()
            passages, topics = await asyncio.to_thread(self._context, text if remember_user else "")
            pull = _Pull(self._stream, self._messages(text, passages, topics, spoken=remember_user))
        cancelled = self._cancel
        stream = self._sentences(pull, marks)

        async def first_then_rest() -> AsyncIterator[str]:
            guard = get_guard()
            try:
                async for sentence in stream:
                    if cancelled.is_set():
                        return
                    sentence = _BLOCK_NAME.sub("book", sentence)  # never name the internal text block
                    clean, verdict = guard.filter(sentence, getattr(self.profile, "talk_language", None))
                    said.append(clean)
                    yield clean
                    if not verdict.ok:
                        return
            except llm.LLMUnavailable as exc:
                log.warning("talk reply unavailable: %s", str(exc)[:200])
                if not said:
                    yield FALLBACK[language]

        source = first_then_rest()
        try:
            try:
                opening = await source.__anext__()
            except StopAsyncIteration:
                return ""
            while wait_for_line and self.session.line_busy(self.session.speaking_id):
                await asyncio.sleep(0.05)

            async def lines() -> AsyncIterator[str]:
                yield opening
                async for sentence in source:
                    yield sentence

            speech = await self.session.speak_stream(lines(), language_for=speech_language)
            await self.session.wait_speaking()
        finally:
            pull.cancel.set()  # finished or interrupted: stop paying for more words
        reply = " ".join(said).strip()
        if intent_task is not None:  # a pin ("English-la pesu") holds from the next turn on
            try:
                self.lang.heard(text, await asyncio.wait_for(intent_task, 3))
            except Exception:  # noqa: BLE001 - no intent: mirroring still works
                pass
        elif self._pin_seen:
            self.lang.heard(text, Intent(language=None, pin=self._pin_seen))
        if reply and remember_user:
            self.lang.check_reply(reply)
        if reply:
            if remember_user:
                self.history.append({"role": "user", "content": strip_pii(text)})
            self.history.append({"role": "assistant", "content": reply})
            del self.history[:-40]
            await asyncio.to_thread(self.memory.note, text if remember_user else "", reply,
                                    {"book": book_nodes(self._passages)} if self._passages else None)
        first_audio = self.session.lines.get(speech, {}).get("first_audio_at")
        try:
            log_turn(self.settings.log_dir, event="talk_turn", provider="sarvam", head_start=head_start,
                     llm_first_ms=_ms(marks.get("llm_first"), heard_at),
                     first_audio_ms=_ms(first_audio, heard_at), greeting=not remember_user)
        except OSError:
            pass
        return reply

    def _context(self, text: str) -> tuple[list[dict], list[str]]:
        passages: list[dict] = []
        topics: list[str] = []
        try:
            self._brief = self.memory.brief()
            topics = self.tools.recent_titles()
            if len(text.split()) >= 2:
                passages = self.tools.search_book(text)["passages"][:2]
            self._passages = passages[:1]  # the book node this reply uses (for history)
        except Exception:  # noqa: BLE001 - the chat works without the book or history
            log.warning("talk context unavailable", exc_info=True)
        return passages, topics


def _ms(at: Optional[float], since: float) -> Optional[int]:
    return None if at is None else round((at - since) * 1000)
