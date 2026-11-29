"""Per-student history and memory (docs/api-history.md, docs/api-sessions.md)."""

from __future__ import annotations

from pathlib import Path
from typing import Optional


def save_reply_audio(turn_id: int, pcm: bytes, sample_rate: int, *,
                     db_file: Optional[Path] = None) -> Optional[dict]:
    """Keep Thunai's spoken reply (16-bit mono PCM) with its history turn, for 30 days.

    turn_id is what TalkMemory.note() returned. Never pass the child's voice. Returns
    {"mime", "bytes", "duration_ms"} or None. Failures are swallowed: audio is a nicety.
    """
    from .. import db as dbmod
    from .sessions import save_reply_audio as _save
    if db_file is None:
        from ..config import load_settings
        db_file = load_settings().db_file
    try:
        dbmod.ensure_migrated(db_file)
        conn = dbmod.connect(db_file)
        try:
            return _save(conn, turn_id, pcm, sample_rate)
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        return None
