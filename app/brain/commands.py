"""Global commands during a lesson, through the voice router (app/voice/router.py, owned by the
router): route(transcript, context) -> Command with action, args, confidence and
needs_confirmation. Until that module exists, the lesson's own typed interpretation (the
`command` field of understand.Reply) stands in for it."""

from __future__ import annotations

import asyncio
import inspect
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

ACTIONS = ("navigate", "start_lesson", "ask_doubt", "revise", "show_report", "switch_profile",
           "change_setting", "repeat", "slower", "stop", "help", "not_understood", "none")
# Actions that take the student out of the lesson: the UI performs them, the lesson ends.
LEAVING = ("navigate", "start_lesson", "ask_doubt", "revise", "show_report", "switch_profile",
           "change_setting")


@dataclass
class Command:
    action: str = "none"
    args: dict = field(default_factory=dict)
    confidence: float = 0.0
    needs_confirmation: bool = False


def _coerce(raw: Any) -> Command:
    if isinstance(raw, Command):
        return raw
    get = (lambda k, d=None: raw.get(k, d)) if isinstance(raw, dict) else \
        (lambda k, d=None: getattr(raw, k, d))
    action = str(get("action", "none") or "none")
    return Command(action=action if action in ACTIONS else "none", args=dict(get("args", {}) or {}),
                   confidence=float(get("confidence", 0.0) or 0.0),
                   needs_confirmation=bool(get("needs_confirmation", False)))


def default_route() -> Optional[Callable]:
    try:
        from ..voice import router  # type: ignore[attr-defined]
    except ImportError:
        return None
    return getattr(router, "route", None)


async def call_route(route: Optional[Callable], transcript: str, context: dict) -> Optional[Command]:
    if route is None:
        return None
    try:
        if inspect.iscoroutinefunction(route):
            raw = await route(transcript, context)
        else:
            raw = await asyncio.to_thread(route, transcript, context)
    except Exception:  # a router failure must not stop the lesson
        return None
    return _coerce(raw)


def from_reply(command: str) -> Command:
    """The lesson's own typed command field as a Command (used without a router)."""
    if command in ("repeat", "stop", "slower", "help", "not_understood"):
        return Command(action=command, confidence=0.7)
    return Command()
