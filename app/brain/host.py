"""Runs lessons on one /ws socket: builds a Lesson for `lesson.start`, forwards the client's
lesson controls to it, and cleans up when the socket closes. Message shapes: docs/ws-protocol.md
("Lesson")."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Callable, Optional

from ..config import Settings
from ..voice.session import VoiceSession
from .commands import default_route
from .content import Library
from .language import LanguageState, setting_reader, setting_writer
from .explain import default_factory as ladder_factory
from .lesson import Lesson
from .ports import Inbox
from .understand import Understand
from .voice import SessionVoice

CONTROLS = ("pick", "confirm", "resume", "retry", "stop", "turn_end", "simpler", "show_answer", "repeat",
            "skip", "goto")
_libraries: dict[str, Library] = {}


def library_for(data_dir: Path) -> Library:
    key = str(Path(data_dir).resolve())
    if key not in _libraries:
        _libraries[key] = Library.from_data_dir(Path(data_dir))
    return _libraries[key]


def reset_libraries() -> None:
    _libraries.clear()


def student_from_cookie(settings: Settings, token: Optional[str]) -> Optional[Any]:
    """The signed-in student's Profile for this socket's session cookie, or None."""
    if not token:
        return None
    try:
        from .. import db
        from ..auth import store

        db.ensure_migrated(settings.db_file)
        conn = db.connect(settings.db_file)
        try:
            found = store.session_profile(conn, token)
        finally:
            conn.close()
        return found[0] if found else None
    except Exception:
        return None


def progress_for(settings: Settings):
    from .. import db
    from ..progress import ProgressStore

    db.ensure_migrated(settings.db_file)
    return ProgressStore(db.connect(settings.db_file))


class LessonHost:
    def __init__(self, session: VoiceSession, settings: Settings, *, student: Any = None,
                 builder: Optional[Callable[..., Lesson]] = None) -> None:
        self.session = session
        self.settings = settings
        self.student = student
        self.builder = builder
        self.lesson: Optional[Lesson] = None
        self.task: Optional[asyncio.Task] = None
        self._voice: Optional[SessionVoice] = None
        self._progress = None

    @property
    def running(self) -> bool:
        return self.task is not None and not self.task.done()

    def _profile_from_student(self) -> None:
        s = self.student
        if s is None:
            return
        merged = {"display_name": s.display_name, "class": s.klass, "medium": s.medium,
                  "talk_language": s.talk_language}
        merged.update(self.session.profile or {})
        self.session.set_profile(merged)

    def build(self, payload: dict) -> Lesson:
        from ..auth.context import profile_prompt_context

        self._profile_from_student()
        inbox = Inbox()
        self._voice = SessionVoice(self.session, inbox)
        if self.builder is not None:
            return self.builder(self._voice, inbox, payload)
        profile_id = getattr(self.student, "id", None)
        if profile_id is not None:
            try:
                self._progress = progress_for(self.settings)
            except Exception:
                self._progress = None
        return Lesson(self._voice, library_for(self.settings.data_dir), Understand(),
                      inbox=inbox, progress=self._progress, profile_id=profile_id,
                      route=default_route(), ladder_factory=ladder_factory(self._progress),
                      language=LanguageState(setting=setting_reader(self.settings, profile_id),
                      save=setting_writer(self.settings, profile_id))
                      if profile_id is not None else None,
                      profile_context=profile_prompt_context(self.session.profile or {}))

    async def handle(self, action: str, payload: dict) -> None:
        send = self.session._send_json
        if action == "start":
            if self.running:
                await send({"type": "error", "code": "lesson_running",
                            "detail": "a lesson is already running"})
                return
            if "profile" in payload:
                self.session.set_profile(payload.get("profile"))
            try:
                self.lesson = self.build(payload)
            except Exception as exc:
                await send({"type": "error", "code": "lesson_unavailable", "detail": type(exc).__name__})
                return
            start = {k: payload.get(k) for k in ("topic_id", "request", "revisit_id", "mode",
                                                  "question", "exercise_id", "marks")
                     if payload.get(k) is not None}
            if getattr(self.session, "gemini", False):  # open the reading voice: first line sooner
                self._warm = asyncio.create_task(self.session.tts_prewarm())
            self.task = asyncio.create_task(self._run(start))
            return
        if action in CONTROLS:
            if self.lesson is None or not self.running:
                await send({"type": "error", "code": "no_lesson", "detail": f"lesson.{action} without a lesson"})
                return
            self.lesson.push({"type": "control", "action": action,
                              **{k: v for k, v in payload.items() if k != "type"}})
            return
        await send({"type": "error", "code": "unknown_type", "detail": f"unknown message type: lesson.{action}"})

    async def _run(self, start: dict) -> None:
        from .modes import run_mode

        try:
            await run_mode(self.lesson, start)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            await self.session._send_json({"type": "lesson.error", "detail": type(exc).__name__})
        finally:
            if self._voice is not None:
                self._voice.detach()
            if self._progress is not None:
                try:
                    self._progress.conn.close()
                except Exception:
                    pass
                self._progress = None

    async def close(self) -> None:
        if self.running:
            self.task.cancel()
            try:
                await self.task
            except (asyncio.CancelledError, Exception):
                pass
