"""One voice for the whole app.

The open conversation, fixed lines, clips and read-aloud answers all use the student's chosen
prebuilt voice on the same Live model, because two models given the same voice name still sound
different. The first Live model that answers becomes the one everything uses; the other is only used
if it stops answering, and then everything moves to it together.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Optional

log = logging.getLogger("kt.voice")
LIVE_MODELS = ("gemini-3.8-live", "gemini-3.1-flash-live-preview")
VOICES = ("Charon", "Aoede")
VOICE = "Charon"  # the default


def known(name: Any) -> str:
    return name if name in VOICES else VOICE


def voice_of(db_file: Path, profile_id: Optional[int]) -> str:
    """The voice this student chose, read now (a change in Settings holds from the next talk)."""
    if profile_id is None:
        return VOICE
    try:
        from .. import db

        conn = db.connect(db_file)
        try:
            row = conn.execute("SELECT voice_name FROM profiles WHERE id = ?", (profile_id,)).fetchone()
        finally:
            conn.close()
        return known(row[0]) if row else VOICE
    except Exception as exc:  # noqa: BLE001 - the default voice speaks
        log.warning("voice choice not read: %s", type(exc).__name__)
        return VOICE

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
