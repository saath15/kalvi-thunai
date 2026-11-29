"""One voice for the whole app.

The open conversation, lesson stories, fixed lines, clips and story read-ahead all use the same
prebuilt voice on the same Live model, because two models given the same voice name still sound
different. The first Live model that answers becomes the one everything uses; the other is only used
if it stops answering, and then everything moves to it together.
"""

from __future__ import annotations

from typing import Optional

LIVE_MODELS = ("gemini-3.8-live", "gemini-3.1-flash-live-preview")
VOICE = "Aoede"

_current: Optional[str] = None


def order(models: tuple[str, ...] = LIVE_MODELS) -> list[str]:
    """The models to try, the one in use first."""
    if _current in models:
        return [_current, *(m for m in models if m != _current)]
    return list(models)


def current(models: tuple[str, ...] = LIVE_MODELS) -> str:
    return order(models)[0]


def worked(model: str) -> None:
    global _current
    _current = model


def reset() -> None:
    global _current
    _current = None
