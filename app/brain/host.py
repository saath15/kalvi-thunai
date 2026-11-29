"""The signed-in student behind a voice socket."""

from __future__ import annotations

from typing import Any, Optional

from ..config import Settings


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
