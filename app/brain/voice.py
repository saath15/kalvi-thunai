"""The adapter between a Lesson and a VoiceSession (app/voice/session.py)."""

from __future__ import annotations

from typing import Any, Optional

from ..voice.session import VoiceSession
from .ports import Inbox

SLOWEST_PACE = 0.7


class SessionVoice:
    """Lesson-facing voice: speaks phrases and book text, opens and closes the STT stream,
    sends lesson events, and feeds the lesson's inbox from the session's sinks."""

    def __init__(self, session: VoiceSession, inbox: Inbox) -> None:
        self.session = session
        self.inbox = inbox
        self._sink = inbox.put
        session.add_sink(self._sink)
        self._current: Optional[str] = None

    def detach(self) -> None:
        self.session.remove_sink(self._sink)

    @property
    def profile(self) -> dict:
        return self.session.profile

    async def say(self, phrase_id: str, values: Optional[dict] = None,
                  language: Optional[str] = None) -> Optional[str]:
        # Names and quoted words may be in Latin script; Bulbul reads mixed text.
        self._current = await self.session.say_phrase(phrase_id, values, allow_latin=True,
                                                      language=language)
        return self._current

    async def speak(self, text: str) -> Optional[str]:
        if not text.strip():
            return None
        self._current = await self.session.speak(text, allow_latin=True)
        return self._current

    def speaking(self) -> bool:
        return self.session.line_busy(self._current)

    async def stop_speaking(self) -> None:
        if self.session.speaking_id is not None:
            await self.session.cut()
        self._current = None

    async def listen(self, keyterms: list[str], mode: str = "answer") -> bool:
        return await self.session.start_listening(keyterms, mode)

    async def unlisten(self) -> None:
        await self.session.stop_listening()

    def set_mode(self, mode: str) -> None:
        self.session.set_mode(mode)

    async def emit(self, event: dict) -> None:
        await self.session._send_json(event)
        if event.get("type") == "lesson.listen":
            state = "teaching" if event.get("kind") == "teach" else "listening"
            await self.session._send_json({"type": "orb", "state": state})
        elif event.get("type") == "lesson.thinking":
            await self.session._send_json({"type": "orb", "state": "thinking"})

    def slower(self) -> None:
        tts = self.session.tts
        pace = getattr(tts, "pace", 1.0)
        tts.pace = max(SLOWEST_PACE, round(pace - 0.15, 2))

    def log(self, **fields: Any) -> None:
        self.session._log(**fields)
