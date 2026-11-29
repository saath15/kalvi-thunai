"""Which family a browser belongs to (the kt_family cookie), and demo families.

Every browser that signs up or logs in gets an httpOnly kt_family cookie (7 days, sliding) for
its family. The "Who's studying?" picker lists only the profiles of that family, so a new
browser on the same server never sees another family's children.

With KT_DEMO_FAMILIES=1 (public demo): a visit with no family cookie creates a new, empty
family. Its parent PIN is set by its first sign-up. Families are capped at 50 new per address and
500 in total per day, and demo families unused for 7 days are deleted with everything in them.
Without the flag the server keeps one family (single device), as before. Admin is global either
way.
"""

from __future__ import annotations

import os
import sqlite3
import time
from typing import Optional

from fastapi import Request, Response

from ..security.limits import take_daily, used_today
from . import audit, security, store
from .errors import ApiError
from .hashing import new_token, token_hash

FAMILY_COOKIE = "kt_family"
FAMILY_SECONDS = 7 * 24 * 3600
MAX_NEW_PER_ADDRESS = 50
MAX_NEW_PER_DAY = 500
ABANDONED_AFTER_S = 7 * 24 * 3600


def demo_enabled() -> bool:
    return os.environ.get("KT_DEMO_FAMILIES", "").strip() == "1"


def has_pin(family: Optional[sqlite3.Row]) -> bool:
    return family is not None and bool(family["parent_pin_hash"])


def _family(db: sqlite3.Connection, family_id: int) -> Optional[sqlite3.Row]:
    return db.execute("SELECT id, parent_pin_hash, demo FROM family WHERE id = ?", (family_id,)).fetchone()


def cookie_family(request: Request, db: sqlite3.Connection) -> Optional[sqlite3.Row]:
    token = request.cookies.get(FAMILY_COOKIE)
    if not token:
        return None
    row = db.execute("SELECT family_id, last_seen FROM family_cookies WHERE token_hash = ?",
                     (token_hash(token),)).fetchone()
    if row is None:
        return None
    t = time.time()
    if t - row["last_seen"] > 3600:  # slide at most hourly
        db.execute("UPDATE family_cookies SET last_seen = ? WHERE token_hash = ?", (t, token_hash(token)))
        db.execute("UPDATE family SET last_seen = ? WHERE id = ?", (t, row["family_id"]))
        db.commit()
    return _family(db, row["family_id"])


def session_family_id(request: Request, db: sqlite3.Connection) -> Optional[int]:
    token = request.cookies.get(security.SESSION_COOKIE)
    found = store.session_profile(db, token) if token else None
    return found[0].family_id if found else None


def set_cookie(response: Response, request: Request, db: sqlite3.Connection, family_id: int) -> None:
    """Give this browser membership of a family (replaces any earlier family cookie)."""
    old = request.cookies.get(FAMILY_COOKIE)
    if old:
        db.execute("DELETE FROM family_cookies WHERE token_hash = ?", (token_hash(old),))
    token = new_token()
    t = time.time()
    db.execute("INSERT INTO family_cookies (token_hash, family_id, created_at, last_seen) VALUES (?, ?, ?, ?)",
               (token_hash(token), family_id, t, t))
    db.execute("UPDATE family SET last_seen = ? WHERE id = ?", (t, family_id))
    db.commit()
    response.set_cookie(FAMILY_COOKIE, token, max_age=FAMILY_SECONDS, path="/", httponly=True,
                        samesite="lax", secure=security.is_https(request))


def current_family(request: Request, db: sqlite3.Connection) -> Optional[sqlite3.Row]:
    """The family this request acts for (parent PIN checks, deletes, sign-up)."""
    if not demo_enabled():
        return store.get_family(db)
    fam = cookie_family(request, db)
    if fam is None:
        sid = session_family_id(request, db)
        fam = _family(db, sid) if sid is not None else None
    return fam


def visible_family(request: Request, db: sqlite3.Connection) -> Optional[sqlite3.Row]:
    """The family whose profiles this browser may list: only one it has a cookie or a session for."""
    if demo_enabled():
        return current_family(request, db)
    fam = store.get_family(db)
    if fam is None:
        return None
    mine = cookie_family(request, db)
    if (mine is not None and mine["id"] == fam["id"]) or session_family_id(request, db) == fam["id"]:
        return fam
    return None


def parent_family_ok(request: Request, db: sqlite3.Connection, family_id: int) -> bool:
    """A fresh parent token for THIS family."""
    token = request.cookies.get(security.PARENT_COOKIE)
    if not token:
        return False
    row = db.execute("SELECT family_id, expires_at FROM parent_sessions WHERE token_hash = ?",
                     (token_hash(token),)).fetchone()
    return bool(row and row["expires_at"] > security.now() and row["family_id"] == family_id)


def cleanup(db: sqlite3.Connection, now: Optional[float] = None) -> int:
    """Delete the empty families of browsers that visited and never signed up (unused for 7 days).
    A family with a student is real and is kept: nobody's progress is ever thrown away."""
    t = time.time() if now is None else now
    n = db.execute("DELETE FROM family WHERE demo = 1 AND COALESCE(last_seen, 0) < ?"
                   " AND NOT EXISTS (SELECT 1 FROM profiles WHERE profiles.family_id = family.id)",
                   (t - ABANDONED_AFTER_S,)).rowcount
    db.commit()
    return n


def ensure_demo_family(request: Request, response: Response, db: sqlite3.Connection) -> sqlite3.Row:
    """This browser's own family, created (empty, no PIN yet) on the first visit."""
    fam = current_family(request, db)
    if fam is not None:
        return fam
    cleanup(db)
    addr = "a:" + audit.ip_digest(db, security.client_ip(request))[:24]  # never the address itself
    if used_today(db, "demo_family", "all") >= MAX_NEW_PER_DAY or \
            used_today(db, "demo_family", addr) >= MAX_NEW_PER_ADDRESS:
        raise ApiError(429, "too_many_families", "Too many new families today. Please try tomorrow.",
                       "இன்று பல புதிய குடும்பங்கள் உருவாகிவிட்டன. நாளை முயற்சிக்கவும்.")
    take_daily(db, "demo_family", "all", MAX_NEW_PER_DAY)
    take_daily(db, "demo_family", addr, MAX_NEW_PER_ADDRESS)
    t = time.time()
    cur = db.execute("INSERT INTO family (parent_pin_hash, created_at, demo, last_seen) VALUES ('', ?, 1, ?)",
                     (store.iso_now(), t))
    family_id = int(cur.lastrowid)
    set_cookie(response, request, db, family_id)
    return _family(db, family_id)
