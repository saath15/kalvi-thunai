"""Fakes for the lesson brain: a virtual clock, a recording voice, a scripted student and a
fake LLM. The fixture packs are STRUCTURAL: opaque ids and placeholder strings only. They hold
no lesson content and must never be read as textbook facts."""

from __future__ import annotations

import asyncio
import heapq
import itertools
import json
from pathlib import Path
from typing import Any, Callable, Optional

import pytest

from app import db
from app.book.store import BookStore
from app.brain.content import Library
from app.brain.lesson import Lesson
from app.brain.listen import Timing
from app.brain.ports import Inbox, inline_runner
from app.brain.understand import (EXAM_SYSTEM, EXERCISE_SYSTEM, INTERPRET_SYSTEM, MINI_STORY_SYSTEM,
                                  SCORE_SYSTEM, StudyHelp, Understand)
from app.progress import ProgressStore

# ---- structural fixture packs ----------------------------------------------------------------
TERMS = ["alphaword", "zebrine", "kwortle", "moplux"]
TA_WORDS = ["ஒன்று", "இரண்டு", "மூன்று", "நான்கு"]


def _idea(tid: str, n: int, chunk: Optional[str] = None) -> dict:
    return {"id": f"{tid}-i{n + 1}", "en": f"placeholder idea {n + 1}",
            "ta": f"மாதிரி கருத்து {TA_WORDS[n]}.", "probe_ta": f"மாதிரி கேள்வி {TA_WORDS[n]}?",
            "terms": [f"{TERMS[n]}"], "chunk_id": chunk or f"{tid}-c{n + 1}", "page": 10 + n}


def make_pack(tid: str, klass: int, *, prereqs: Optional[list[dict]] = None,
              covers: Optional[list[str]] = None, stories: bool = True, title: str = "") -> dict:
    ideas = [_idea(tid, n) for n in range(4)]
    story_ids = covers if covers is not None else [i["id"] for i in ideas[:3]]
    bank = []
    if stories:
        bank.append({"id": f"{tid}-s1", "setting": "placeholder",
                     "sentences": [{"ta": f"மாதிரி கதை வரி {TA_WORDS[k]}.", "idea_ids": [iid]}
                                   for k, iid in enumerate(story_ids)],
                     "approved": False, **({"covers": story_ids} if covers is not None else {})})
        bank.append({"id": f"{tid}-s2", "setting": "placeholder",
                     "sentences": [{"ta": "மாதிரி இரண்டாம் கதை.", "idea_ids": story_ids}],
                     "approved": False})
    return {"id": tid, "section_id": tid, "class": klass, "medium": "en", "chapter": 1,
            "chapter_title": "placeholder chapter", "title_en": title or f"Placeholder {tid}",
            "title_ta": f"மாதிரி பாடம் {tid}", "page": 10, "pages": [10, 11],
            "key_ideas": ideas, "terms": [{"en": t, "ta": "மாதிரி சொல்"} for t in TERMS],
            "prerequisites": prereqs or [], "exercise_questions": [
                {"id": f"{tid}-q1", "text": "placeholder exercise question", "part": "short",
                 "printed_page": 12}],
            "story_bank": bank}


def write_library(root: Path, packs: list[dict]) -> Path:
    (root / "packs").mkdir(parents=True, exist_ok=True)
    topics = []
    for p in packs:
        (root / "packs" / f"{p['id']}.json").write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")
        topics.append({k: p[k] for k in ("id", "title_en", "title_ta", "class", "medium", "chapter",
                                         "chapter_title", "page", "pages", "section_id")}
                      | {"pack": f"packs/{p['id']}.json", "key_ideas": p["key_ideas"],
                         "prerequisites": [q["section_id"] for q in p["prerequisites"]]})
    (root / "topics.json").write_text(json.dumps({"topics": topics}, ensure_ascii=False), encoding="utf-8")
    return root


def standard_packs(covers: Optional[list[str]] = None) -> list[dict]:
    low = make_pack("c7-x", 7, title="Placeholder lower section")
    main = make_pack("c8-a", 8, covers=covers, prereqs=[
        {"section_id": "c7-x", "reason": "placeholder", "chunk_id": "c8-a-c4", "class": 7,
         "title_en": "Placeholder lower section"}])
    other = [make_pack(f"c8-{x}", 8) for x in ("b", "c", "d")]
    return [main, low] + other


# ---- clock, voice, student -----------------------------------------------------------------
class FakeClock:
    def __init__(self) -> None:
        self.t = 0.0
        self._q: list = []
        self._seq = itertools.count()

    def now(self) -> float:
        return self.t

    def at(self, delay: float, inbox: Inbox, event: dict) -> None:
        heapq.heappush(self._q, (self.t + delay, next(self._seq), inbox, event))

    def _fire(self) -> None:
        while self._q and self._q[0][0] <= self.t + 1e-9:
            _, _, inbox, ev = heapq.heappop(self._q)
            inbox.put(ev)

    async def wait(self, inbox: Inbox, timeout: float) -> Optional[dict]:
        await asyncio.sleep(0)
        self._fire()
        item = inbox.get_nowait()
        if item is not None:
            return item
        self.t += timeout
        self._fire()
        if self.t > 3600:
            raise AssertionError("lesson ran for an hour of virtual time")
        return inbox.get_nowait()


class FakeVoice:
    def __init__(self, clock: FakeClock, profile: Optional[dict] = None) -> None:
        self.clock = clock
        self.profile = profile or {"display_name": "Student", "class": 8, "medium": "tamil",
                                   "talk_language": "tanglish"}
        self.events: list[dict] = []
        self.spoken: list[tuple] = []
        self.times: list[float] = []
        self.languages: list = []
        self.listening = False
        self.listen_calls: list[list[str]] = []
        self.stt_ok = True
        self.mode = "answer"
        self.modes: list[str] = []
        self.logs: list[dict] = []
        self.line_s = 0.0  # virtual seconds each line plays
        self._busy_until = 0.0
        self.on_emit: Optional[Callable[[dict], None]] = None
        self.pace = 1.0
        self.stops = 0

    async def say(self, phrase_id: str, values: Optional[dict] = None,
                  language: Optional[str] = None) -> Optional[str]:
        self.spoken.append(("say", phrase_id, values or {}))
        self.languages.append(language)
        self.times.append(round(self.clock.t, 2))
        self._busy_until = self.clock.t + self.line_s
        return f"s{len(self.spoken)}"

    async def speak(self, text: str) -> Optional[str]:
        self.spoken.append(("speak", text, {}))
        self.times.append(round(self.clock.t, 2))
        self._busy_until = self.clock.t + self.line_s
        return f"s{len(self.spoken)}"

    def speaking(self) -> bool:
        return self.clock.t < self._busy_until

    async def stop_speaking(self) -> None:
        self.stops += 1
        self._busy_until = self.clock.t

    async def listen(self, keyterms: list[str], mode: str = "answer") -> bool:
        self.listen_calls.append(list(keyterms))
        self.listening = self.stt_ok
        return self.stt_ok

    async def unlisten(self) -> None:
        self.listening = False

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self.modes.append(mode)

    async def emit(self, event: dict) -> None:
        event = {**event, "_t": round(self.clock.t, 2)}
        self.events.append(event)
        if self.on_emit:
            self.on_emit(event)

    def slower(self) -> None:
        self.pace -= 0.15

    def log(self, **fields: Any) -> None:
        self.logs.append(fields)

    # helpers for asserts
    def said(self) -> list[str]:
        return [s[1] for s in self.spoken if s[0] == "say"]

    def when(self, phrase_id: str) -> list[float]:
        return [t for s, t in zip(self.spoken, self.times) if s[1] == phrase_id]

    def of(self, kind: str) -> list[dict]:
        return [e for e in self.events if e["type"] == f"lesson.{kind}"]


def utter(text: str, start: float = 0.3, voice_s: float = 1.0, final_after: float = 0.4) -> list:
    """Events for one utterance: VAD start, a partial, VAD end, then the final."""
    out = [(start, {"type": "vad", "event": "speech_start"})]
    if text:
        out.append((start + 0.2, {"type": "partial", "text": text.split()[0]}))
    out += [(start + voice_s, {"type": "vad", "event": "speech_end"}),
            (start + voice_s + final_after, {"type": "final", "text": text})]
    return out


class Student:
    """Answers each `lesson.listen` with the next scripted reply (a list of (delay, event)),
    a string (one utterance) or None (silence)."""

    def __init__(self, clock: FakeClock, inbox: Inbox, replies: list) -> None:
        self.clock, self.inbox = clock, inbox
        self.replies = list(replies)
        self.asked: list[str] = []
        self.tap_done = True

    def __call__(self, event: dict) -> None:
        if event["type"] != "lesson.listen":
            return
        self.asked.append(event["kind"])
        if not self.replies:
            return
        r = self.replies.pop(0)
        if r is None:
            return
        if callable(r):
            r = r()
        events = utter(r) if isinstance(r, str) else r
        if event["kind"] == "teach" and isinstance(r, str) and self.tap_done:
            # B3: the teach turn ends when the student taps "Mudinjidhu / I'm done"
            events = events + [(events[-1][0] + 3.0, {"type": "control", "action": "turn_end"})]
        for delay, ev in events:
            self.clock.at(delay, self.inbox, ev)


# ---- fake LLM ------------------------------------------------------------------------------
class FakeLLM:
    """llm.complete-compatible. Interpretation: `replies` maps an utterance to typed fields
    (default: an answer with no yes/no). Scoring: an idea is covered when its placeholder term
    is in the transcript, unless `scores` overrides it. Mini-story: a placeholder."""

    def __init__(self) -> None:
        self.replies: dict[str, dict] = {}
        self.scores: Optional[Callable[[str, list[str]], list[dict]]] = None
        self.calls: list[str] = []
        self.down = False

    class R:
        def __init__(self, text: str) -> None:
            self.text = text

    def __call__(self, messages: list, **kw: Any):
        from app.book.llm import LLMUnavailable

        system = messages[0]["content"]
        user = messages[-1]["content"]
        if self.down:
            raise LLMUnavailable("fake outage")
        if system.startswith(INTERPRET_SYSTEM[:40]):
            self.calls.append("interpret")
            said = user.split('STUDENT SAID: "', 1)[1].rsplit('"', 1)[0]
            out = {"reply": "none", "correction": None, "finished": False, "command": "none",
                   "choice": None, "distress": False, "answer": True}
            out.update(self.replies.get(said, {}))
            return self.R(json.dumps(out))
        if system.startswith(SCORE_SYSTEM[:40]):
            self.calls.append("score")
            transcript = user.split("TRANSCRIPT:\n", 1)[1].strip().strip('"')
            ids = [line.split(":", 1)[0][2:] for line in user.splitlines() if line.startswith("- ")]
            if self.scores:
                return self.R(json.dumps({"ideas": self.scores(transcript, ids)}))
            ideas = []
            for iid in ids:
                n = int(iid.rsplit("-i", 1)[1]) - 1
                term = TERMS[n]
                if term in transcript:
                    ideas.append({"idea_id": iid, "status": "covered", "evidence": f"{term} sonnen"
                                  if f"{term} sonnen" in transcript else term})
                else:
                    ideas.append({"idea_id": iid, "status": "missing", "evidence": ""})
            return self.R(json.dumps({"ideas": ideas}))
        if system.startswith(MINI_STORY_SYSTEM[:40]):
            self.calls.append("mini_story")
            return self.R(json.dumps({"story": " ".join(["மாதிரி"] * 50)}))
        if system.startswith(EXERCISE_SYSTEM[:40]):
            self.calls.append("exercise")
            ids = [line.split(":", 1)[0][2:] for line in user.splitlines() if line.startswith("- ")]
            return self.R(json.dumps({"hints": ["மாதிரி குறிப்பு ஒன்று", "மாதிரி குறிப்பு இரண்டு"],
                                      "answer": "placeholder full answer", "idea_ids": ids[:2]}))
        if system.startswith(EXAM_SYSTEM[:40]):
            self.calls.append("exam")
            self.last_exam = system + user
            return self.R(json.dumps({"answer": "மாதிரி பதில் placeholder"}))
        raise AssertionError("unexpected prompt")


# ---- fixtures ------------------------------------------------------------------------------
@pytest.fixture
def lib_dir(tmp_path):
    return write_library(tmp_path / "data", standard_packs())


@pytest.fixture
def library(lib_dir):
    store = BookStore(lib_dir)

    def finder(speech: str, k: int) -> list[dict]:
        # the real finder ranks by the hybrid index; here: cards in a fixed order
        cards = [store.card(t) for t in store.topics if t["class"] == 8]
        return cards[:k]

    return Library(store, finder=finder)


@pytest.fixture
def progress(tmp_path):
    path = tmp_path / "app.db"
    db.migrate(path)
    c = db.connect(path)
    c.execute("INSERT INTO family (id, parent_pin_hash, created_at) VALUES (1, 'x', 't')")
    c.execute(
        "INSERT INTO profiles (id, family_id, display_name, username, credential_type, password_hash,"
        " class, school, board, medium, talk_language, avatar, parent_consent, consent_at, created_at,"
        " updated_at) VALUES (1, 1, 'p', 'p', 'pin', 'h', 8, 's', 'TN_STATE_BOARD', 'tamil', 'tamil',"
        " 'leaf', 1, 't', 't', 't')")
    c.commit()
    return ProgressStore(c)


class Rig:
    def __init__(self, library, progress, timing: Optional[Timing] = None, route=None) -> None:
        self.clock = FakeClock()
        self.inbox = Inbox()
        self.voice = FakeVoice(self.clock)
        self.llm = FakeLLM()
        self.progress = progress
        self.lesson = Lesson(self.voice, library, Understand(self.llm), clock=self.clock,
                             inbox=self.inbox, progress=progress, profile_id=1, route=route,
                             timing=timing or Timing(), runner=inline_runner)
        self.lesson.study = StudyHelp(self.llm)
        self.student: Optional[Student] = None

    def script(self, replies: list) -> Student:
        self.student = Student(self.clock, self.inbox, replies)
        self.voice.on_emit = self.student
        return self.student

    def control(self, delay: float, action: str, **fields: Any) -> None:
        self.clock.at(delay, self.inbox, {"type": "control", "action": action, **fields})

    def run(self, start: Optional[dict] = None):
        return asyncio.run(asyncio.wait_for(self.lesson.run(start or {}), 30))

    def run_mode(self, start: dict):
        from app.brain.modes import run_mode

        return asyncio.run(asyncio.wait_for(run_mode(self.lesson, start), 30))


@pytest.fixture
def rig(library, progress):
    return Rig(library, progress)


@pytest.fixture
def make_rig(library, progress):
    return lambda **kw: Rig(library, progress, **kw)
