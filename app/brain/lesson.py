"""The lesson state machine (spec steps 1-7 and the failure rules), as one coroutine.

    topic -> story -> flip -> teach -> score -> unsure -> praise -> gap loop
          -> (early-class prerequisite) -> finish (idea map, revisits, progress)

The lesson drives a Voice (app/brain/voice.py wraps the voice session) and reads events from
its Inbox: captions, VAD edges, barge-in, playback ends and client controls. Every question
goes through `ask()`, so distress, noise, corrections and global commands behave the same at
every step. Time comes from an injectable clock so tests run the 3-minute rules instantly.

Speech is interpreted by the LLM into typed fields (understand.Reply); the only word list is
the distress list in data/distress.json.
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from rapidfuzz import fuzz

from . import distress as distress_mod
from .commands import LEAVING, Command, call_route, from_reply
from .content import Idea, Library, Topic
from .explain import event_fields, field as xfield
from .language import Intent, LanguageState
from .listen import Listener, Timing, TurnSpec, probe_spec, short_spec, teach_spec
from .ports import Clock, Inbox, RealClock, Runner, Voice, thread_runner
from .terms import unsure_hits
from .understand import IdeaScore, Reply, ScoreResult, Understand

MAX_GAP_IDEAS = 3
MAX_STORY_REPLAYS = 2
PRAISE_WORDS = 8
PREREQ_STORY_WORDS = 170  # about one minute of speech
NEEDS_WORK = 0.4


class LessonStop(Exception):
    """The student (or the UI) ended the lesson."""


class GotoStep(Exception):
    """The student jumped: "teach" opens the teach-back turn now, "check" scores what was
    explained so far and starts the probes (the lesson.goto tap or the typed `goto` intent)."""

    def __init__(self, step: str) -> None:
        super().__init__(step)
        self.step = step


class Left(LessonStop):
    """A global command took the student to another screen."""

    def __init__(self, command: Command) -> None:
        super().__init__(command.action)
        self.command = command


@dataclass
class Turn:
    text: str = ""
    reason: str = ""                 # silence | max | no_answer | finished | client | offer | ...
    control: Optional[dict] = None   # a tap from the UI (pick, confirm)
    heard: bool = False
    noise: int = 0


@dataclass
class IdeaState:
    idea: Idea
    status: str = "missing"
    first_status: str = "missing"
    evidence: str = ""
    probe_attempts: int = 0


@dataclass
class LessonResult:
    topic_id: Optional[str] = None
    ideas: list[IdeaState] = field(default_factory=list)
    stopped: Optional[str] = None
    saved: bool = False
    gaps: list[dict] = field(default_factory=list)


def shorten(text: str, words: int = PRAISE_WORDS) -> str:
    parts = text.split()
    return " ".join(parts[:words])


def replace_heard(transcript: str, correction: str) -> tuple[str, str]:
    """Put the student's correction where the misheard words were: the run of words (same
    length as the correction) most similar to it. Returns (new transcript, replaced words)."""
    words = transcript.split()
    fix = correction.split()
    if not words or not fix:
        return (f"{transcript} {correction}".strip(), "")
    n = min(len(fix), len(words))
    best, at = 0.0, -1
    for i in range(len(words) - n + 1):
        score = fuzz.ratio(" ".join(words[i:i + n]).lower(), correction.lower())
        if score > best:
            best, at = score, i
    if at < 0 or best < 50:
        return f"{transcript} {correction}".strip(), ""
    old = " ".join(words[at:at + n])
    return " ".join(words[:at] + fix + words[at + n:]), old


class Lesson:
    def __init__(self, voice: Voice, library: Library, understand: Understand, *,
                 clock: Optional[Clock] = None, inbox: Optional[Inbox] = None,
                 progress=None, profile_id: Optional[int] = None,
                 route: Optional[Callable] = None, timing: Optional[Timing] = None,
                 runner: Runner = thread_runner, profile_context: str = "",
                 distress_path: Optional[str] = None,
                 ladder_factory: Optional[Callable[[dict], Any]] = None,
                 language: Optional[LanguageState] = None) -> None:
        self.voice = voice
        self.library = library
        self.understand = understand
        self.clock = clock or RealClock()
        self.inbox = inbox if inbox is not None else Inbox()
        self.progress = progress
        self.profile_id = profile_id
        self.route = route
        self.t = timing or Timing()
        self.run_fn = runner
        self.profile_context = profile_context
        self.distress_path = distress_path or str(distress_mod.DEFAULT_PATH)
        self.step = "idle"
        self.topic: Optional[Topic] = None
        self.result = LessonResult()
        self.session_id: Optional[int] = None
        self.listening = False
        self.keyterms: list[str] = []
        self.prereq_done = False
        self.paused = False
        self._last_prompt: Optional[Callable] = None
        self.transcript = ""
        self.told: set[str] = set()  # idea ids a story told in this lesson
        # The explanation ladder (app/explain) for the idea being worked on, if installed.
        self.ladder_factory = ladder_factory
        self.ladder: Any = None
        self.ladder_key: Optional[tuple] = None
        self.current_idea: Optional[Idea] = None
        # L1: fixed lines and generated text follow the language of the last utterance.
        self.lang = language or LanguageState(
            setting=lambda: (getattr(self.voice, "profile", {}) or {}).get("talk_language"))

    # ---- small helpers ----------------------------------------------------------------------
    @property
    def profile(self) -> dict:
        return getattr(self.voice, "profile", {}) or {}

    @property
    def name(self) -> str:
        return str(self.profile.get("display_name") or "")

    def push(self, event: dict) -> None:
        self.inbox.put(event)

    async def emit(self, _event: str, **fields: Any) -> None:
        await self.voice.emit({"type": f"lesson.{_event}", **fields})

    async def set_step(self, step: str, **fields: Any) -> None:
        self.step = step
        await self.emit("state", step=step, **fields)

    def now(self) -> float:
        return self.clock.now()

    def _is_distress(self, text: str) -> bool:
        return distress_mod.is_distress(text, self.distress_path)

    # ---- speaking ---------------------------------------------------------------------------
    async def say(self, phrase_id: str, **values: Any) -> str:
        sid = await self.voice.say(phrase_id, {k: str(v) for k, v in values.items()} or None,
                                   language=self.lang.phrase_language())
        return await self._await_speech(sid)

    async def speak(self, text: str) -> str:
        sid = await self.voice.speak(text)
        return await self._await_speech(sid)

    async def _await_speech(self, sid: Optional[str]) -> str:
        """Wait for a line to finish. 'barged' when the student cut in: the line stops and what
        they said stays queued for the next turn. Captions heard over a line that finished
        normally are echo or side talk and are dropped."""
        if sid is None:
            return "done"
        held: list[dict] = []
        while self.voice.speaking():
            ev = await self.clock.wait(self.inbox, self.t.tick_s)
            if ev is None:
                continue
            kind = ev.get("type")
            if kind == "barge_in":
                await self.voice.stop_speaking()
                self.inbox.putback(held)
                return "barged"
            if kind == "control":
                if ev.get("action") == "goto" and ev.get("step") in ("teach", "check") and self.topic is not None:
                    await self.voice.stop_speaking()
                    raise GotoStep(ev["step"])
                await self._control_while_busy(ev, held)
                continue
            if kind == "final" and self._is_distress(ev.get("text", "")):
                await self.voice.stop_speaking()
                await self.distress()
                return "paused"
            held.append(ev)
        self.inbox.putback([e for e in held if e.get("type") == "control"])
        return "done"

    async def _control_while_busy(self, ev: dict, held: list[dict]) -> None:
        action = ev.get("action")
        if action == "stop":
            raise LessonStop("client")
        held.append(ev)

    # ---- listening --------------------------------------------------------------------------
    async def ensure_listening(self, keyterms: Optional[list[str]] = None) -> bool:
        terms = keyterms if keyterms is not None else self.keyterms
        if self.listening and terms == self.keyterms:
            return True
        if self.listening:
            await self.voice.unlisten()
            self.listening = False
        self.keyterms = list(terms)
        ok = await self.voice.listen(self.keyterms, "answer")
        self.listening = ok
        return ok

    async def listen(self, spec: TurnSpec, *, on_final: Optional[Callable] = None,
                     on_tick: Optional[Callable] = None) -> Turn:
        """One listening turn. Distress pauses inside it (the Turn comes back 'resumed')."""
        lst = Listener(spec, self.now())
        await self.emit("listen", kind=spec.kind, end_silence_s=spec.end_silence_s,
                        no_answer_s=spec.no_answer_s, max_s=spec.max_s)
        pending: list[asyncio.Task] = []
        try:
            while True:
                ev = await self.clock.wait(self.inbox, self.t.tick_s)
                now = self.now()
                if ev is not None:
                    kind = ev.get("type")
                    if kind == "vad":
                        if ev.get("event") == "speech_start":
                            lst.speech_start(now)
                        elif ev.get("event") == "speech_end":
                            lst.speech_end(now)
                    elif kind == "partial":
                        lst.partial(ev.get("text", ""), now)
                    elif kind == "final":
                        text = ev.get("text", "")
                        if self._is_distress(text):
                            await self.distress()
                            return Turn(reason="resumed")
                        self.lang.heard(text)
                        if not lst.final(text, now):
                            await self.emit("noise")
                            await self.voice.say("noise")  # teaching goes on; no wait
                        elif on_final is not None and text.strip():
                            pending.append(asyncio.ensure_future(on_final(text)))
                    elif kind == "control":
                        action = ev.get("action")
                        if action == "stop":
                            raise LessonStop("client")
                        if action == "turn_end":
                            lst.end("client")
                        elif action == "goto" and ev.get("step") in ("teach", "check") and self.topic is not None:
                            if spec.kind == "teach":
                                if ev["step"] == "check":
                                    lst.end("client")  # score what was explained so far
                            else:
                                raise GotoStep(ev["step"])
                        elif action in ("pick", "confirm", "retry", "simpler", "show_answer") or \
                                (action == "repeat" and spec.kind != "teach"):
                            return Turn(text=lst.text, reason="control", control=ev,
                                        heard=lst.heard_anything)
                        elif action == "skip" and spec.kind != "teach":
                            # the "I don't know / skip" tap: no answer to this question
                            return Turn(text="", reason="skipped", heard=lst.heard_anything)
                    elif kind == "barge_in":
                        await self.voice.stop_speaking()
                if on_tick is not None:
                    await on_tick(lst)
                for task in [p for p in pending if p.done()]:
                    pending.remove(task)
                    verdict = task.result()
                    if verdict == "finished":
                        lst.end("finished")
                    elif verdict == "distress":
                        await self.distress()
                        return Turn(reason="resumed")
                decision = lst.poll(self.now())
                if decision is None:
                    continue
                if decision == "nudge":
                    await self.emit("nudge")
                    await self.voice.say("silence_nudge")
                    continue
                if decision == "backchannel":
                    if not self.voice.speaking():  # never over a line being heard
                        await self.emit("backchannel")
                        await self.voice.say("filler_mm")
                    continue
                if decision == "offer":
                    return Turn(reason="offer", noise=lst.noise_count)
                if decision.startswith("end:"):
                    if decision == "end:max" and spec.kind == "teach":
                        await self.emit("wrap_up")
                        await self.voice.say("teach_wrap")
                    if pending:  # an end-of-teaching check still running: give it a moment
                        await asyncio.wait(pending, timeout=2.0)
                    return Turn(text=lst.text, reason=decision[4:], heard=lst.heard_anything,
                                noise=lst.noise_count)
        finally:
            for p in pending:
                p.cancel()

    # ---- questions --------------------------------------------------------------------------
    async def interpret(self, text: str, asked: str, options: Optional[list[str]] = None) -> Reply:
        reply = await self.run_fn(self.understand.interpret, text, asked, options)
        if reply.pin_language != "none":
            self.lang.heard(text, Intent(language=None, pin=reply.pin_language))
            await self.emit("language", pinned=self.lang.pinned, target=self.lang.target())
        return reply

    @property
    def llm_context(self) -> str:
        """The profile block plus the reply language for generated text."""
        return f"{self.profile_context}\nWrite in {self.lang.target()}.".strip()

    async def ask(self, prompt: Callable, spec: TurnSpec, asked: str,
                  options: Optional[list[str]] = None, *, interpret: bool = True
                  ) -> tuple[Turn, Optional[Reply]]:
        """Speak a prompt, listen, interpret. Re-asks after a distress pause, handles global
        commands (repeat replays the prompt) and returns (turn, reply)."""
        repeats = 0
        while True:
            self._last_prompt = prompt
            r = await prompt()
            if r == "paused":
                continue
            turn = await self.listen(spec)
            if turn.reason == "resumed":
                continue
            if turn.control is not None and turn.control.get("action") == "simpler":
                prompt = await self.simpler_now(prompt)
                continue
            if turn.control is not None and turn.control.get("action") == "repeat" and repeats < 3:
                repeats += 1  # the "say it again" tap
                continue
            if turn.control is not None or not turn.text.strip() or not interpret:
                return turn, None
            reply = await self.interpret(turn.text, asked, options)
            if reply.distress:
                await self.distress()
                continue
            if reply.goto in ("teach", "check") and self.topic is not None:
                raise GotoStep(reply.goto)
            handled = await self.command(turn.text, reply)
            if handled == "simpler":
                prompt = await self.simpler_now(prompt)
                continue
            if handled == "repeat" and repeats < 2:
                repeats += 1
                continue
            if handled in ("repeat", "handled"):
                continue
            return turn, reply

    async def command(self, text: str, reply: Reply) -> Optional[str]:
        """Global commands: stop, repeat, slower, help; anything leaving the lesson ends it.
        The router is called only when the utterance is not a direct answer or is a command."""
        if reply.answer and reply.command == "none":
            return None
        cmd = await call_route(self.route, text, {"screen": "lesson", "step": self.step,
                                                  "topic_id": self.topic.id if self.topic else None})
        if cmd is None or cmd.action == "none":
            cmd = from_reply(reply.command)
        if cmd.action == "none":
            return None
        await self.emit("command", action=cmd.action, args=cmd.args,
                        needs_confirmation=cmd.needs_confirmation)
        if cmd.action == "stop":
            raise LessonStop("student")
        if cmd.action == "repeat":
            return "repeat"
        if cmd.action == "slower":
            self.voice.slower()
            return "repeat"
        if cmd.action == "help":
            await self.say("help")
            return "repeat"
        if cmd.action == "not_understood":
            return "simpler"
        if cmd.action in LEAVING and not cmd.needs_confirmation and cmd.confidence >= 0.6:
            raise Left(cmd)
        return None

    async def yes_no(self, prompt: Callable, asked: str) -> tuple[Optional[bool], Optional[Reply], Turn]:
        turn, reply = await self.ask(prompt, short_spec(self.t, "confirm"), asked)
        if turn.control is not None and turn.control.get("action") == "confirm":
            return bool(turn.control.get("yes")), None, turn
        if reply is None:
            return None, None, turn
        if reply.correction:
            return None, reply, turn
        return (True if reply.yes else False if reply.no else None), reply, turn

    # ---- distress ---------------------------------------------------------------------------
    async def distress(self) -> None:
        """Say the Tele-MANAS line, show 14416 and pause until Resume. The words that triggered
        it are not kept anywhere: not in the transcript, not in a log."""
        self.paused = True
        await self.voice.stop_speaking()
        line = distress_mod.helpline(self.distress_path)
        await self.emit("distress", helpline=line.get("number", "14416"),
                        service=line.get("name", "Tele-MANAS"))
        await self.emit("paused")
        self.voice.log(event="lesson_distress", step=self.step)  # no text, ever
        await self.voice.say("distress")
        while True:
            ev = await self.clock.wait(self.inbox, self.t.tick_s)
            if ev and ev.get("type") == "control":
                if ev.get("action") == "resume":
                    break
                if ev.get("action") == "stop":
                    raise LessonStop("client")
        self.inbox.drain()  # nothing said during the pause is used
        self.paused = False
        await self.emit("resumed")
        await self.say("resume_ok")

    # ---- run --------------------------------------------------------------------------------
    async def run(self, start: Optional[dict] = None) -> LessonResult:
        start = start or {}
        try:
            revisit = None
            if start.get("revisit_id") is not None and self.progress is not None:
                revisit = next((r for r in self.progress.due_revisits(self.profile_id, now=1e12)
                                if r["id"] == start["revisit_id"]), None)
                if revisit:
                    start = {**start, "topic_id": revisit["topic_id"]}
            topic = await self.choose_topic(start)
            if topic is None:
                self.result.stopped = "no_topic"
                return self.result
            self.topic = topic
            self.result.topic_id = topic.id
            self.result.ideas = [IdeaState(i) for i in topic.ideas]
            kind = "revisit" if revisit else "lesson"
            if self.progress is not None and self.profile_id is not None:
                self.session_id = self.progress.start_session(self.profile_id, topic.id, kind)
            await self.ensure_listening(topic.keyterms())
            step = "teach" if revisit else "story"
            jumped = False
            while True:
                try:
                    if step == "story":
                        await self.tell_story(topic)
                        await self.term_cards(topic)
                        step = "teach"
                    if step == "teach":
                        await self.teach_back(topic, flip=not jumped)
                    else:
                        await self.check_now(topic)
                    break
                except GotoStep as go:
                    await self.emit("goto", step=go.step, from_step=self.step)
                    step, jumped = go.step, True
            await self.finish(topic, revisit)
        except Left as left:
            self.result.stopped = f"left:{left.command.action}"
            await self._end_partial()
        except LessonStop as stop:
            self.result.stopped = str(stop) or "stopped"
            try:
                await self.say("lesson_stop")
            except LessonStop:
                pass
            await self._end_partial()
        finally:
            if self.listening:
                try:
                    await self.voice.unlisten()
                except Exception:
                    pass
                self.listening = False
            await self.emit("done", stopped=self.result.stopped, saved=self.result.saved,
                            topic_id=self.result.topic_id)
        return self.result

    async def _end_partial(self) -> None:
        if self.progress is not None and self.session_id is not None:
            try:
                self.progress.end_session(self.session_id)
            except Exception:
                pass

    # ---- step 1: topic ----------------------------------------------------------------------
    async def stt_down(self, cards: list[dict]) -> Optional[Topic]:
        """STT down: topic cards plus a retry button; wait for a tap or a retry."""
        await self.emit("stt_down", cards=cards, retry=True)
        await self.say("stt_down")
        while True:
            ev = await self.clock.wait(self.inbox, self.t.tick_s)
            if not ev or ev.get("type") != "control":
                continue
            action = ev.get("action")
            if action == "stop":
                raise LessonStop("client")
            if action == "pick" and ev.get("topic_id"):
                return self.library.topic(str(ev["topic_id"]))
            if action == "retry":
                if await self.ensure_listening(self._search_terms()):
                    await self.emit("stt_up")
                    return None
                await self.emit("stt_down", cards=cards, retry=True)

    async def need_ears(self, topic: Topic) -> None:
        """Teaching needs speech-to-text: while it is down, show the retry button and wait."""
        while not await self.ensure_listening(topic.keyterms()):
            await self.emit("stt_down", cards=[topic.card()], retry=True)
            await self.say("stt_down")
            while True:
                ev = await self.clock.wait(self.inbox, self.t.tick_s)
                if ev and ev.get("type") == "control":
                    if ev.get("action") == "stop":
                        raise LessonStop("client")
                    if ev.get("action") in ("retry", "pick"):
                        break
        await self.emit("stt_up")

    def _search_terms(self) -> list[str]:
        cards = self.library.cards_for(self.profile, k=50)
        return [c["title_en"] for c in cards if c.get("title_en")][:50]

    async def choose_topic(self, start: dict) -> Optional[Topic]:
        await self.set_step("topic")
        if start.get("topic_id"):
            return self.library.topic(str(start["topic_id"]))
        while not await self.ensure_listening(self._search_terms()):
            picked = await self.stt_down(self.library.cards_for(self.profile))
            if picked is not None:
                return picked
        request = str(start.get("request") or "").strip()
        tries = 0
        while True:
            if not request:
                if tries >= 2:
                    cards = self.library.cards_for(self.profile)
                    return await self.pick_from(cards, first_prompt=False)
                greet = (lambda: self.say("greeting", name=self.name)) if self.name and tries == 0 \
                    else (lambda: self.say("greeting_anon")) if tries == 0 else \
                    (lambda: self.say("topic_not_found"))
                turn, _ = await self.ask(greet, short_spec(self.t, "topic"), "", interpret=False)
                if turn.control and turn.control.get("action") == "pick":
                    return self.library.topic(str(turn.control["topic_id"]))
                request = turn.text.strip()
                tries += 1
                if not request:
                    continue
            cards = await self.run_fn(self.library.find, request, self.profile, 3)
            request = ""
            if not cards:
                continue
            topic = await self.confirm_topic(cards)
            if topic is not None:
                return topic
            tries = 0

    async def confirm_topic(self, cards: list[dict]) -> Optional[Topic]:
        card = cards[0]
        await self.emit("topic_confirm", card=card)
        asked = f"Is the topic '{card.get('title_en')}' (page {card.get('page')}) right?"
        prompt = lambda: self.say("confirm_topic", page=card.get("page") or "",  # noqa: E731
                                  topic=card.get("title_ta") or card.get("title_en"))
        for attempt in range(2):
            yes, reply, turn = await self.yes_no(prompt, asked)
            if turn.control and turn.control.get("action") == "pick":
                return self.library.topic(str(turn.control["topic_id"]))
            if yes:
                return self.library.topic(card["id"])
            if reply is not None and reply.correction:
                again = await self.run_fn(self.library.find, reply.correction, self.profile, 3)
                if again:
                    return await self.confirm_topic(again)
            if yes is False or attempt == 1:
                return await self.pick_from(cards)
        return await self.pick_from(cards)

    async def pick_from(self, cards: list[dict], first_prompt: bool = True) -> Optional[Topic]:
        """Misheard or unknown topic: show up to 3 closest cards; the student names or taps one,
        or says another topic."""
        cards = cards[:3]
        if not cards:
            return None
        await self.emit("topic_cards", cards=cards)
        options = [f"{c.get('title_en')} / {c.get('title_ta')}" for c in cards]
        for _ in range(3):
            turn, reply = await self.ask(lambda: self.say("topic_pick"), short_spec(self.t, "pick"),
                                         "Which of these topics?", options)
            if turn.control and turn.control.get("action") == "pick":
                return self.library.topic(str(turn.control["topic_id"]))
            if reply is None:
                continue
            if reply.choice:
                return self.library.topic(cards[reply.choice - 1]["id"])
            said = reply.correction or turn.text
            if said and reply.reply == "none":
                found = await self.run_fn(self.library.find, said, self.profile, 3)
                if found:
                    return await self.confirm_topic(found)
        return None

    # ---- step 2: story ----------------------------------------------------------------------
    async def tell_story(self, topic: Topic, n: int = 0) -> None:
        await self.set_step("story", topic=topic.card())
        replays = 0
        sentences = topic.story(n)
        self.told |= set(topic.covers(n))
        await self.emit("story_start", covers=topic.covers(n), total=len(sentences), story=n)
        i = 0
        while i < len(sentences):
            s = sentences[i]
            await self.emit("story", index=i, total=len(sentences), idea_ids=s["idea_ids"],
                            text=s["ta"])
            self.current_idea = next((topic.idea(x) for x in s["idea_ids"] if topic.idea(x)), None)
            r = await self.speak(s["ta"])
            if r == "barged":
                turn = await self.listen(short_spec(self.t, "interrupt"))
                if turn.text.strip():
                    reply = await self.interpret(turn.text, "The app is telling a story.")
                    if reply.goto in ("teach", "check"):
                        raise GotoStep(reply.goto)
                    handled = None if reply.distress else await self.command(turn.text, reply)
                    if reply.distress:
                        await self.distress()
                    elif handled == "simpler":
                        await self.simpler_now(None)
                    elif handled == "repeat" and replays < MAX_STORY_REPLAYS:
                        replays += 1
                        i = 0
                        continue
                # carry on from the sentence that was cut
                continue
            i += 1
        # Then listen 5 s: "Innoru thadava sollu" replays.
        while True:
            turn = await self.listen(TurnSpec("story_tail", end_silence_s=self.t.short_end_s,
                                              no_answer_s=self.t.story_tail_s,
                                              max_s=self.t.answer_max_s))
            if (turn.control or {}).get("action") == "repeat" and replays < MAX_STORY_REPLAYS:
                replays += 1  # the "tell it again" tap
                for j, s in enumerate(sentences):
                    await self.emit("story", index=j, total=len(sentences), idea_ids=s["idea_ids"],
                                    text=s["ta"])
                    await self.speak(s["ta"])
                continue
            if not turn.text.strip():
                return
            reply = await self.interpret(turn.text, "The app just finished telling a story.")
            if reply.distress:
                await self.distress()
                continue
            if reply.goto in ("teach", "check") and self.topic is not None:
                raise GotoStep(reply.goto)
            handled = await self.command(turn.text, reply)
            if handled == "simpler":
                self.current_idea = None  # about the whole story: its first idea
                await self.simpler_now(None)
                continue
            if handled == "repeat" and replays < MAX_STORY_REPLAYS:
                replays += 1
                for j, s in enumerate(sentences):
                    await self.emit("story", index=j, total=len(sentences), idea_ids=s["idea_ids"],
                                    text=s["ta"])
                    await self.speak(s["ta"])
                continue
            return

    async def term_cards(self, topic: Topic) -> None:
        """English-medium students get the English exam term beside the Tamil word."""
        if self.profile.get("medium") != "english":
            return
        cards = [{"en": str(t["en"]), "ta": str(t["ta"])} for t in topic.terms
                 if t.get("en") and t.get("ta")]
        if not cards:
            return
        await self.emit("term_cards", topic_id=topic.id, terms=cards[:12])
        await self.say("terms_card")

    # ---- steps 3-5: flip, teach, score ------------------------------------------------------
    async def teach_turn(self, topic: Topic, *, flip: bool = True) -> Turn:
        """Flip line, then the teach turn (B3: pauses never end it; the done tap, a spoken
        "finished" or the 4-minute cap does). Live scores go out about every 5 s of new speech."""
        offered = False
        while True:
            if not self.listening:
                await self.need_ears(topic)
            if flip:
                await self.set_step("flip")
                if await self.say("flip") == "paused":
                    continue
            flip = True  # after a pause or a story replay the flip line comes back
            await self.set_step("teach")
            # The engine's own 2 s pause fillers stay off: the lesson's backchannel is the
            # only sound while the student teaches.
            self.voice.set_mode("answer")
            self._live = {"task": None, "text": "", "voiced": 0.0, "result": None, "topic": topic,
                          "at": None}
            turn = await self.listen(teach_spec(self.t, offered=offered), on_final=self._teach_check,
                                     on_tick=self._live_tick)
            await self._live_finish()
            if turn.reason == "resumed":
                continue
            if turn.reason == "offer" and not offered:
                offered = True
                yes, _, _ = await self.yes_no(lambda: self.say("story_again_offer"),
                                              "Shall I tell the story again?")
                if yes:
                    await self.tell_story(topic, 1)
                continue
            return turn

    async def _live_tick(self, lst: Listener) -> None:
        """Incremental scoring while the student teaches: after about live_score_s seconds of
        new speech (or a dozen new words), rescore the transcript so far in the background and
        send lesson.live_scores so the idea map turns green as they go."""
        live = self._live
        task = live["task"]
        if task is not None:
            if not task.done():
                return
            live["task"] = None
            try:
                text, result = task.result()
            except Exception:
                return
            live["result"] = (text, result)
            await self.emit("live_scores", ideas=[
                {"idea_id": s.idea_id, "status": s.status, "evidence": s.evidence}
                for s in result.ideas], covered=[s.idea_id for s in result.ideas if s.status != "missing"])
        text = lst.text
        if not text or text == live["text"]:
            return
        new_words = len(text.split()) - len(live["text"].split())
        since = self.now() - live["at"] if live.get("at") is not None else 0.0
        if lst.voiced_total - live["voiced"] + 1e-6 < self.t.live_score_s and new_words < 12                 and since + 1e-6 < self.t.live_score_s:
            return
        live["text"], live["voiced"], live["at"] = text, lst.voiced_total, self.now()
        topic = live["topic"]

        async def work():
            res = await self.run_fn(self.understand.score, topic, text, None, self.profile_context)
            return text, res

        live["task"] = asyncio.ensure_future(work())

    async def _live_finish(self) -> None:
        task = getattr(self, "_live", {}).get("task")
        if task is not None and not task.done():
            task.cancel()

    async def _teach_check(self, text: str) -> Optional[str]:
        """Each final while teaching: has the student said they are done? A stop ends it."""
        reply = await self.interpret(text, "The student is teaching the topic back to the app.")
        if reply.distress:
            return "distress"
        if reply.command == "stop" or reply.goto == "check":
            return "finished"
        return "finished" if reply.finished else None

    async def score(self, topic: Topic, transcript: str, idea_ids: Optional[list[str]] = None,
                    *, filler_played: bool = False) -> ScoreResult:
        """Score with the never-silent filler: within 1 s (already played at the turn end when
        filler_played), repeated if the result takes longer than 4 s."""
        t0 = self.now()
        if not filler_played:
            await self.voice.say("thinking")
        await self.emit("thinking")
        task = asyncio.ensure_future(self.run_fn(self.understand.score, topic, transcript, idea_ids,
                                                 self.profile_context))
        repeats = 0
        held: list[dict] = []
        while not task.done():
            ev = await self.clock.wait(self.inbox, self.t.tick_s)
            if ev is not None:
                if ev.get("type") == "control" and ev.get("action") == "stop":
                    task.cancel()
                    raise LessonStop("client")
                held.append(ev)
            if not task.done() and self.now() - t0 >= 4.0 * (repeats + 1) and repeats < 2:
                repeats += 1
                if not self.voice.speaking():
                    await self.voice.say("thinking")
            await asyncio.sleep(0)
        self.inbox.putback([e for e in held if e.get("type") == "control"])
        result = task.result()
        self.voice.log(event="score", ms=round((self.now() - t0) * 1000), source=result.source,
                       ideas=len(result.ideas), fillers=repeats + 1)
        return result

    async def check_now(self, topic: Topic) -> None:
        """"Test pannu": score what was explained so far (nothing yet: every idea is open) and
        start the probes."""
        await self.set_step("score")
        text = self.transcript or ""
        if text.strip():
            result = await self.score(topic, text)
            self._apply(result, first=True)
            await self.emit_scores(result)
        else:
            await self.emit("scores", source="none", transcript="", accepted_terms=[],
                            ideas=[{"idea_id": s.idea.id, "status": s.status, "evidence": s.evidence}
                                   for s in self.result.ideas])
        await self.ensure_listening(topic.keyterms())
        await self.gap_loop(topic)

    async def teach_back(self, topic: Topic, *, flip: bool = True) -> None:
        turn = await self.teach_turn(topic, flip=flip)
        # Turn end: the filler plays at once, without waiting for the last final.
        await self.set_step("score")
        await self.voice.say("thinking")
        await self.voice.unlisten()  # mic off; the last final arrives before this returns
        self.listening = False
        transcript = turn.text
        late = [e for e in self.inbox.drain() if e.get("type") == "final"]
        for e in late:
            text = e.get("text", "").strip()
            if text and not self._is_distress(text):
                transcript = f"{transcript} {text}".strip()
        self.transcript = transcript
        live = getattr(self, "_live", None) or {}
        last = live.get("result")
        if last is not None and last[0] == transcript:
            result = last[1]  # the live score already covers every word
        else:
            result = await self.score(topic, transcript, filler_played=True)
        self._apply(result, first=True)
        await self.emit_scores(result)
        await self.ensure_listening(topic.keyterms())
        await self.unsure(topic)
        await self.praise()
        await self.gap_loop(topic)

    def _apply(self, result: ScoreResult, *, first: bool = False, upgrade_only: bool = False) -> None:
        rank = {"missing": 0, "partly": 1, "covered": 2}
        for st in self.result.ideas:
            s = result.get(st.idea.id)
            if s is None:
                continue
            if upgrade_only and rank[s.status] <= rank[st.status]:
                continue
            st.status, st.evidence = s.status, s.evidence
            if first:
                st.first_status = s.status

    async def emit_scores(self, result: ScoreResult) -> None:
        await self.emit("scores", source=result.source, transcript=result.transcript,
                        accepted_terms=result.accepted_terms,
                        ideas=[{"idea_id": s.idea_id, "status": s.status, "evidence": s.evidence}
                               for s in result.ideas])

    def state(self, idea_id: str) -> IdeaState:
        return next(s for s in self.result.ideas if s.idea.id == idea_id)

    async def apply_correction(self, topic: Topic, correction: str,
                               idea_ids: Optional[list[str]] = None) -> None:
        """'illa, X-nu sonnen': fix the caption, then rescore."""
        new, old = replace_heard(self.transcript, correction)
        await self.emit("caption_fix", before=old, after=correction, transcript=new)
        self.transcript = new
        result = await self.score(topic, new, idea_ids)
        self._apply(result, upgrade_only=True)
        await self.emit_scores(result)

    # ---- unsure, praise ---------------------------------------------------------------------
    async def unsure(self, topic: Topic) -> None:
        covered = {s.idea.id for s in self.result.ideas if s.status == "covered"}
        hits = unsure_hits(self.transcript, topic.ideas, covered)
        if not hits:
            return
        h = hits[0]
        await self.set_step("unsure", term=h.term, heard=h.heard)
        yes, reply, _ = await self.yes_no(lambda: self.say("unsure_term", term=h.term),
                                          f"Did you say '{h.term}'?")
        if reply is not None and reply.correction:
            await self.apply_correction(topic, reply.correction)
            return
        if yes:
            for iid in h.idea_ids:
                st = self.state(iid)
                if st.status != "covered":
                    st.status, st.evidence = "covered", h.heard
            await self.emit("unsure_resolved", term=h.term, covered=list(h.idea_ids))

    async def praise(self) -> None:
        await self.set_step("praise")
        first = next((s for s in self.result.ideas if s.status == "covered" and s.evidence), None)
        if first is None:
            await self.say("nice_try")
        else:
            await self.say("praise", idea=shorten(first.evidence))

    # ---- step 6: gap loop -------------------------------------------------------------------
    async def gap_loop(self, topic: Topic) -> None:
        missing = [s for s in self.result.ideas if s.status == "missing"]
        partly = [s for s in self.result.ideas if s.status == "partly"]
        for st in (missing + partly)[:MAX_GAP_IDEAS]:
            await self.gap_idea(topic, st)

    async def probe_answer(self, topic: Topic, st: IdeaState, prompt: Callable) -> tuple[str, str]:
        """Ask a probe; returns (status, evidence) of the answer for that one idea."""
        while True:
            turn, reply = await self.ask(prompt, probe_spec(self.t), f"Probe question: {st.idea.probe_ta}")
            st.probe_attempts += 1
            if not turn.text.strip():
                return "missing", ""
            answer = turn.text
            if reply is not None and reply.correction:
                answer, old = replace_heard(answer, reply.correction)
                await self.emit("caption_fix", before=old, after=reply.correction, transcript=answer)
            result = await self.score(topic, answer, [st.idea.id])
            s = result.get(st.idea.id) or IdeaScore(st.idea.id, "missing")
            await self.emit("probe_score", idea_id=st.idea.id, status=s.status, evidence=s.evidence)
            return s.status, s.evidence

    async def gap_idea(self, topic: Topic, st: IdeaState) -> None:
        await self.set_step("gap", idea_id=st.idea.id)
        self.current_idea = st.idea
        async def probe() -> str:
            return await self.speak(st.idea.probe_ta)

        async def first_probe() -> str:
            # An idea the story did not tell: say so, it is in their book.
            if st.idea.id not in self.told:
                await self.say("not_told")
            return await probe()

        await self.emit("gap_kind", idea_id=st.idea.id,
                        told=st.idea.id in self.told)
        misses = 0
        prompt: Callable = first_probe
        while True:
            await self.emit("gap_idea", idea_id=st.idea.id, attempt=misses + 1)
            status, evidence = await self.probe_answer(topic, st, prompt)
            if status == "covered":
                st.status, st.evidence = "covered", evidence
                await self.say("gap_right")
                await self.emit("idea_update", idea_id=st.idea.id, status="covered")
                return
            misses += 1
            exp = await self.explain_at(topic, st.idea, 1 + misses) if misses <= 2 else None
            if exp == "distress":
                await self.distress()
                exp = None
            if exp is not None:
                # The ladder explains one level simpler (2 everyday, 3 like to a 7-year-old);
                # its check question's answer is scored like any probe answer.
                prompt = self._ladder_prompt(exp, probe)
            elif misses == 1:
                async def prompt() -> str:  # re-ask once
                    await self.say("reask_probe")
                    return await probe()
            elif misses == 2:
                story = await self.mini_story(topic, st.idea)

                async def prompt() -> str:  # mini-story, then ask again
                    await self.say("ministory_intro")
                    await self.emit("mini_story", idea_id=st.idea.id, text=story)
                    await self.speak(story)
                    return await probe()
            else:
                if st.status == "missing":
                    st.status = "partly"
                    st.evidence = ""
                await self.emit("idea_update", idea_id=st.idea.id, status=st.status)
                await self.prerequisite(topic, st)
                return

    # ---- the explanation ladder ------------------------------------------------------------
    async def _ladder(self, topic: Optional[Topic], idea: Optional[Idea],
                      question: Optional[str] = None):
        """The ladder for this idea (or question), started fresh when the subject changes.
        Returns (ladder, explanation from start() or None when it was already started)."""
        if self.ladder_factory is None:
            return None, None
        key = (topic.id if topic else None, idea.id if idea else None, question)
        try:
            if self.ladder is None:
                profile = {**self.profile, "id": self.profile_id}
                self.ladder = await self.run_fn(self.ladder_factory, profile)
            if self.ladder_key != key:
                self.ladder_key = key
                if idea is not None and topic is not None:
                    exp = await self.run_fn(lambda: self.ladder.start(idea=(topic.id, idea.id)))
                else:
                    exp = await self.run_fn(self.ladder.start, question or (topic.title_en if topic else ""))
                return self.ladder, exp
        except Exception:
            self.voice.log(event="ladder_error", step=self.step)
            return None, None
        return self.ladder, None

    async def explain_at(self, topic: Topic, idea: Idea, level: int):
        """Walk the ladder down to `level` for this idea. None when there is no ladder;
        "distress" when the ladder refused for distress (the Tele-MANAS flow takes over)."""
        ladder, exp = await self._ladder(topic, idea)
        if ladder is None:
            return None
        try:
            while (xfield(ladder, "level", 1) or 1) < level:
                before = xfield(ladder, "level", 1)
                exp = await self.run_fn(ladder.simpler)
                if xfield(ladder, "level", 1) == before:
                    break
        except Exception:
            self.voice.log(event="ladder_error", step=self.step)
            return None
        if exp is None:
            return None
        if xfield(exp, "refusal") == "distress":
            return "distress"
        return exp

    async def present(self, exp, **extra: Any) -> str:
        """Speak one explanation sentence by sentence (levels 3 and 4: each tiny step, then
        its "purinjudha?"), after telling the UI its level and page citations."""
        await self.emit("explain", idea_id=self.current_idea.id if self.current_idea else None,
                        **event_fields(exp), **extra)
        steps = xfield(exp, "steps", []) or []
        r = "done"
        if steps and (xfield(exp, "level", 1) or 1) >= 3:
            for st in steps:
                for line in xfield(st, "sentences", []) or []:
                    r = await self.speak(line)
                check = xfield(st, "check")
                if check:
                    r = await self.speak(check)
        else:
            for line in xfield(exp, "sentences", []) or []:
                r = await self.speak(line)
        return r

    def _ladder_prompt(self, exp, probe: Callable) -> Callable:
        async def prompt() -> str:
            await self.present(exp)
            check = xfield(exp, "check_question")
            return await (self.speak(check) if check else probe())
        return prompt

    async def _noop(self) -> str:
        return "done"

    async def simpler_now(self, prompt: Optional[Callable]) -> Callable:
        """'puriyala' or the Simpler button: one ladder level down for the current idea, then
        the question again (the ladder's check question when it has one)."""
        topic, idea = self.topic, self.current_idea
        if topic is not None and idea is None and topic.ideas:
            idea = topic.ideas[0]
        await self.emit("simpler", idea_id=idea.id if idea else None)
        exp = None
        if topic is not None and idea is not None:
            ladder, _ = await self._ladder(topic, idea)
            if ladder is not None:
                try:
                    exp = await self.run_fn(ladder.simpler)
                except Exception:
                    exp = None
        if exp is not None and xfield(exp, "refusal") == "distress":
            await self.distress()
            return prompt or self._noop
        if exp is None:
            # No ladder: the idea's own Tamil line from the book, then the question again.
            if idea is not None:
                await self.speak(idea.ta)
            return prompt or self._noop
        await self.present(exp)
        check = xfield(exp, "check_question")
        if check and prompt is not None:
            return lambda: self.speak(check)
        return prompt or self._noop

    async def mini_story(self, topic: Topic, idea: Idea) -> str:
        story = await self.run_fn(self.understand.mini_story, topic, idea, "", self.llm_context)
        if story:
            return story
        # No LLM: the pack's own story sentences about this idea, else the idea's Tamil line.
        lines = [s["ta"] for story_ in topic.stories for s in story_ if idea.id in s["idea_ids"]]
        return " ".join(lines[:3]) or idea.ta

    # ---- situation E: the early-class gap ---------------------------------------------------
    def _weak_or_unseen(self, prereq: Topic) -> tuple[bool, Optional[float]]:
        if self.progress is None or self.profile_id is None:
            return True, None
        rows = self.progress.mastery_for(self.profile_id, prereq.id)
        if not rows:
            return True, None
        avg = sum(r["score"] for r in rows) / len(rows)
        return avg < NEEDS_WORK, round(avg, 3)

    def _prereq_order(self, topic: Topic, idea: Idea) -> list[dict]:
        def rank(p: dict) -> tuple:
            same_chunk = bool(idea.chunk_id) and p.get("chunk_id") == idea.chunk_id
            return (not same_chunk,)
        return sorted(topic.prerequisites, key=rank)

    async def prerequisite(self, topic: Topic, st: IdeaState) -> None:
        """An idea still fails after the probes: trace it to an earlier (maybe lower-class)
        section the topic builds on; if the student is weak or new there, offer a 1-minute
        story from that section's pack, then come back."""
        if self.prereq_done:
            return
        for p in self._prereq_order(topic, st.idea):
            pre = self.library.section(str(p.get("section_id", "")))
            if pre is None or pre.id == topic.id:
                continue
            weak, score = self._weak_or_unseen(pre)
            if not weak:
                continue
            self.prereq_done = True
            klass = pre.klass or p.get("class")
            label = f"Class {klass} > {pre.title_en}" if klass else pre.title_en
            gap_id = None
            if self.progress is not None and self.profile_id is not None:
                gap_id = self.progress.record_gap(self.profile_id, topic.id, st.idea.id, pre.id)
            gap = {"idea_id": st.idea.id, "prerequisite": pre.card(), "label": label,
                   "mastery": score, "reason": p.get("reason"), "gap_id": gap_id, "fixed": False}
            self.result.gaps.append(gap)
            await self.emit("gap_found", **gap)
            await self.set_step("prerequisite", section_id=pre.id)
            yes, _, _ = await self.yes_no(
                lambda: self.say("prereq_offer", topic=pre.title_ta or pre.title_en),
                f"Shall we first talk a little about '{pre.title_en}'?")
            if not yes:
                await self.say("ok_next")
                return
            await self.emit("prerequisite", card=pre.card(), label=label)
            exp = await self.explain_at(topic, st.idea, 4)
            if exp == "distress":
                await self.distress()
                return
            if exp is not None:
                await self.present(exp, prerequisite=pre.id)  # level 4: break down, climb back
            else:
                told = 0
                for i, s in enumerate(pre.story(0)):
                    if told >= PREREQ_STORY_WORDS:
                        break
                    await self.emit("story", index=i, idea_ids=s["idea_ids"], text=s["ta"],
                                    prerequisite=pre.id)
                    await self.speak(s["ta"])
                    told += len(s["ta"].split())
            if self.progress is not None and gap_id is not None:
                self.progress.fix_gap(gap_id)
            gap["fixed"] = True
            await self.emit("gap_fixed", idea_id=st.idea.id, section_id=pre.id, gap_id=gap_id)
            await self.say("prereq_back")
            await self.set_step("gap", idea_id=st.idea.id, after_prerequisite=True)
            status, evidence = await self.probe_answer(topic, st, lambda: self.speak(st.idea.probe_ta))
            if status == "covered":
                st.status, st.evidence = "covered", evidence
                await self.say("gap_right")
                await self.emit("idea_update", idea_id=st.idea.id, status="covered")
            return

    # ---- step 7: finish ---------------------------------------------------------------------
    async def finish(self, topic: Topic, revisit: Optional[dict] = None) -> None:
        await self.set_step("finish")
        await self.emit("idea_map", topic=topic.card(), page=topic.page, ideas=[
            {"idea_id": s.idea.id, "en": s.idea.en, "ta": s.idea.ta, "status": s.status,
             "first_status": s.first_status, "evidence": s.evidence, "page": s.idea.page}
            for s in self.result.ideas], gaps=self.result.gaps)
        self.save(topic, revisit)
        await self.say("finish")

    def save(self, topic: Topic, revisit: Optional[dict]) -> None:
        if self.progress is None or self.profile_id is None or self.session_id is None:
            return
        for s in self.result.ideas:
            self.progress.record_idea(self.session_id, s.idea.id, s.status, s.evidence or None,
                                      s.probe_attempts)
        if revisit:
            self.progress.complete_revisit(revisit["id"])
        else:
            self.progress.schedule_revisits(self.profile_id, topic.id)
        self.progress.end_session(self.session_id)
        self.result.saved = True
