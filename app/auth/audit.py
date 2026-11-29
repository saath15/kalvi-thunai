"""Audit log of parent PIN and admin sign-in attempts (shown to the parent in Settings).

What is stored: time, kind, the admin username tried (null for the parent PIN), an 8-hex-digit
HMAC of the client IP under a random per-install salt, and the student profile whose session
was attached, if any. What is never stored: the attempted PIN or password (not even part of it)
and the raw IP. Identical events in a run less than a minute apart collapse into one row with a
count. Only the newest MAX_ROWS rows are kept.
"""

from __future__ import annotations

import hashlib
import hmac
import sqlite3
from datetime import datetime, timezone
from typing import Optional

from . import security

MAX_ROWS = 500
COLLAPSE_SECONDS = 60
KINDS = ("parent_pin_failed", "parent_pin_locked", "parent_pin_ok",
         "admin_login_failed", "admin_login_locked", "admin_login_ok")


def _salt(db: sqlite3.Connection) -> bytes:
    row = db.execute("SELECT value FROM install_secrets WHERE name = 'audit_ip_salt'").fetchone()
    return bytes.fromhex(row[0])


def ip_digest(db: sqlite3.Connection, ip: str) -> str:
    """Full HMAC-SHA256 of the IP under the install salt (rate-limit keys)."""
    return hmac.new(_salt(db), ip.encode("utf-8", "ignore"), hashlib.sha256).hexdigest()


def ip_hash(db: sqlite3.Connection, ip: str) -> str:
    """The 8-hex-digit form shown in the audit log."""
    return ip_digest(db, ip)[:8]


def record(db: sqlite3.Connection, kind: str, *, ip: str, subject: Optional[str] = None,
           profile_id: Optional[int] = None) -> None:
    """Add one event and commit (callers usually raise right after)."""
    if kind not in KINDS:
        raise ValueError(f"unknown audit kind {kind}")
    t = security.now()
    h = ip_hash(db, ip)
    last = db.execute("SELECT id, kind, subject, ip_hash, profile_id, last_ts FROM audit_log "
                      "ORDER BY id DESC LIMIT 1").fetchone()
    if (last and last["kind"] == kind and last["subject"] == subject and last["ip_hash"] == h
            and last["profile_id"] == profile_id and t - last["last_ts"] < COLLAPSE_SECONDS):
        db.execute("UPDATE audit_log SET count = count + 1, last_ts = ? WHERE id = ?",
                   (t, last["id"]))
    else:
        db.execute("INSERT INTO audit_log (ts, last_ts, kind, subject, ip_hash, profile_id) "
                   "VALUES (?, ?, ?, ?, ?, ?)", (t, t, kind, subject, h, profile_id))
        db.execute("DELETE FROM audit_log WHERE id NOT IN "
                   "(SELECT id FROM audit_log ORDER BY id DESC LIMIT ?)", (MAX_ROWS,))
    db.commit()


def _iso(t: float) -> str:
    return datetime.fromtimestamp(t, tz=timezone.utc).isoformat(timespec="seconds")


def events(db: sqlite3.Connection, limit: int = 50) -> list[dict]:
    rows = db.execute("SELECT ts, last_ts, kind, subject, ip_hash, profile_id, count "
                      "FROM audit_log ORDER BY last_ts DESC, id DESC LIMIT ?", (limit,)).fetchall()
    return [{"ts": _iso(r["last_ts"]), "first_ts": _iso(r["ts"]), "kind": r["kind"],
             "subject": r["subject"], "ip_hash": r["ip_hash"], "count": r["count"],
             "profile_id": r["profile_id"]} for r in rows]
