"""Evaluation prototype switches (KT_EVALUATION=1; off by default).

The prototype is for adult evaluators of the hackathon, not for children yet:
  - an 18+ gate: the confirmation is only a server-issued httpOnly cookie whose SHA-256 and time
    are stored (no birth date). Sign-up, spoken sign-up and the voice socket refuse without it;
  - a banner, an /about page, and noindex everywhere (meta, X-Robots-Tag, robots.txt).
None of this changes which voice or AI provider is used.
"""

from __future__ import annotations

import os
import sqlite3
import time
from typing import Any, Optional

from fastapi import Depends, Request

from ..auth.context import get_db
from ..auth.errors import ApiError
from ..auth.hashing import token_hash

ADULT_COOKIE = "kt_adult"
ADULT_SECONDS = 30 * 24 * 3600

GATE_TEXT = (
    "This hosted preview of Kalvi Thunai is for adult evaluators (18+), for privacy "
    "and safety compliance. A version for children will run with verified parent consent.")
BANNER_TEXT = (
    "Your voice and typed words are processed by a third-party speech AI service to "
    "answer you. Voice recordings of the student are not stored.")


def enabled() -> bool:
    return os.environ.get("KT_EVALUATION", "").strip() == "1"


def adult_confirmed_token(db: sqlite3.Connection, token: Optional[str]) -> bool:
    if not token:
        return False
    row = db.execute("SELECT confirmed_at FROM adult_confirmations WHERE token_hash = ?",
                     (token_hash(token),)).fetchone()
    return bool(row and time.time() - row["confirmed_at"] < ADULT_SECONDS)


def adult_confirmed(request: Request, db: sqlite3.Connection) -> bool:
    return adult_confirmed_token(db, request.cookies.get(ADULT_COOKIE))


def require_adult(request: Request, db: sqlite3.Connection = Depends(get_db)) -> None:
    """Route dependency: in evaluation mode, refuse without the 18+ confirmation."""
    if enabled() and not adult_confirmed(request, db):
        raise ApiError(403, "adult_confirmation_required",
                       "This prototype is for adults (18+). Please confirm on the first screen.",
                       "இந்த முன்மாதிரி பெரியவர்களுக்கு (18+) மட்டும்.")


def socket_allowed(ws: Any, db_file) -> bool:
    """The voice socket's handshake check (the same rule as require_adult)."""
    if not enabled():
        return True
    from .. import db as dbmod
    dbmod.ensure_migrated(db_file)
    conn = dbmod.connect(db_file)
    try:
        return adult_confirmed_token(conn, ws.cookies.get(ADULT_COOKIE))
    finally:
        conn.close()
