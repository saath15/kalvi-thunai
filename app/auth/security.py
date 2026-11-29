"""Request-level guards: Origin check, client IP, cookies, and login rate limiting.

Rate limiting keeps a failure count per (scope, key) in login_attempts. Once a key reaches its
threshold it is locked for 30 s, and every further failure doubles the lock (60 s, 120 s, ...)
up to one hour. A success clears the key. Failures older than an hour are forgotten.
IP keys are stored as a salted HMAC (see audit.ip_digest), never as the raw address.
"""

from __future__ import annotations

import ipaddress
import os
import sqlite3
import time
from typing import Optional
from urllib.parse import urlsplit

from fastapi import Request, Response

from .errors import ApiError

SESSION_COOKIE = "kt_session"
PARENT_COOKIE = "kt_parent"
SESSION_SECONDS = 30 * 24 * 3600
SESSION_REFRESH_AFTER = 3600  # slide the expiry at most once an hour
PARENT_SECONDS = 10 * 60
# Admin sessions: a different cookie name and path, so the browser never sends the admin token to
# student routes, and student tokens are looked up in a different table.
ADMIN_COOKIE = "kt_admin"
ADMIN_PATH = "/api/admin"
ADMIN_SECONDS = 12 * 3600

THRESHOLDS = {"user": 5, "ip": 20, "parent": 5, "admin": 5}
BASE_LOCK = 30
MAX_LOCK = 3600
FORGET_AFTER = 3600

DEFAULT_DEV_ORIGINS = "http://localhost:5173,http://127.0.0.1:5173"
_UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


def now() -> float:
    """Wall clock, a function so tests can move time."""
    return time.time()


# --- Origin ---------------------------------------------------------------------------------

def _allowed_extra_origins() -> set[str]:
    raw = os.environ.get("AUTH_ALLOWED_ORIGINS")
    if raw is None:
        raw = DEFAULT_DEV_ORIGINS
    return {o.strip().rstrip("/").lower() for o in raw.split(",") if o.strip()}


def _request_host(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-host")
    host = (fwd.split(",")[0] if fwd else request.headers.get("host", "")).strip().lower()
    return host


def check_origin(request: Request) -> None:
    """Reject state-changing requests that a browser sent from another site."""
    if request.method not in _UNSAFE:
        return
    if request.headers.get("sec-fetch-site", "").lower() == "cross-site":
        raise _bad_origin()
    origin = request.headers.get("origin")
    if not origin:
        return  # non-browser client, or same-origin request from an old browser
    origin = origin.strip().rstrip("/").lower()
    if origin in _allowed_extra_origins():
        return
    parts = urlsplit(origin)
    if parts.scheme in ("http", "https") and parts.netloc and parts.netloc == _request_host(request):
        return
    raise _bad_origin()


def _bad_origin() -> ApiError:
    return ApiError(403, "bad_origin", "Cross-site requests are not allowed.",
                    "வேறு தளத்திலிருந்து வரும் கோரிக்கை ஏற்கப்படாது.")


# --- Client and cookies ---------------------------------------------------------------------

def is_https(request: Request) -> bool:
    proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    return proto == "https" or request.url.scheme == "https"


def client_ip(request: Request) -> str:
    """The peer address; behind a local reverse proxy, the right-most X-Forwarded-For hop."""
    peer = request.client.host if request.client else "unknown"
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        try:
            addr = ipaddress.ip_address(peer)
            if addr.is_loopback or addr.is_private:
                return fwd.split(",")[-1].strip() or peer
        except ValueError:
            pass
    return peer


def set_session_cookie(response: Response, request: Request, token: str) -> None:
    response.set_cookie(SESSION_COOKIE, token, max_age=SESSION_SECONDS, path="/",
                        httponly=True, samesite="lax", secure=is_https(request))


def set_parent_cookie(response: Response, request: Request, token: str) -> None:
    response.set_cookie(PARENT_COOKIE, token, max_age=PARENT_SECONDS, path="/",
                        httponly=True, samesite="strict", secure=is_https(request))


def set_admin_cookie(response: Response, request: Request, token: str) -> None:
    response.set_cookie(ADMIN_COOKIE, token, max_age=ADMIN_SECONDS, path=ADMIN_PATH,
                        httponly=True, samesite="lax", secure=is_https(request))


def clear_cookie(response: Response, request: Request, name: str) -> None:
    response.delete_cookie(name, path=ADMIN_PATH if name == ADMIN_COOKIE else "/", httponly=True,
                           samesite="strict" if name == PARENT_COOKIE else "lax",
                           secure=is_https(request))


# --- Rate limiting --------------------------------------------------------------------------

def _stored_key(db: sqlite3.Connection, scope: str, key: str) -> str:
    """IP keys are kept only as a salted HMAC, never as the raw address."""
    if scope != "ip":
        return key
    from .audit import ip_digest
    return ip_digest(db, key)


def _row(db: sqlite3.Connection, scope: str, key: str) -> Optional[sqlite3.Row]:
    key = _stored_key(db, scope, key)
    return db.execute("SELECT failures, locked_until, last_failure_at FROM login_attempts "
                      "WHERE scope = ? AND key = ?", (scope, key)).fetchone()


def locked_error(retry_after: int) -> ApiError:
    retry_after = max(1, int(retry_after))
    return ApiError(
        429, "locked",
        f"Too many wrong tries. Try again in {retry_after} seconds.",
        f"பல முறை தவறாக உள்ளிட்டீர்கள். {retry_after} விநாடிகள் கழித்து மீண்டும் முயலுங்கள்.",
        headers={"Retry-After": str(retry_after)},
        retry_after=retry_after,
    )


def check_not_locked(db: sqlite3.Connection, keys: list[tuple[str, str]]) -> None:
    """Raise 429 if any (scope, key) is locked right now."""
    t = now()
    wait = 0.0
    for scope, key in keys:
        row = _row(db, scope, key)
        if row and row["locked_until"] > t:
            wait = max(wait, row["locked_until"] - t)
    if wait > 0:
        raise locked_error(int(wait + 0.999))


def record_failure(db: sqlite3.Connection, keys: list[tuple[str, str]]) -> tuple[int, int]:
    """Count one failure on every key and commit at once (the caller then raises).

    Returns (attempts_left before lockout on the tightest key, lock seconds now in force).
    """
    t = now()
    attempts_left = 10**6
    lock_for = 0
    for scope, key in keys:
        threshold = THRESHOLDS[scope]
        row = _row(db, scope, key)
        failures = row["failures"] if row else 0
        if row and t - row["last_failure_at"] > FORGET_AFTER and row["locked_until"] <= t:
            failures = 0
        failures += 1
        locked_until = 0.0
        if failures >= threshold:
            seconds = min(MAX_LOCK, BASE_LOCK * 2 ** (failures - threshold))
            locked_until = t + seconds
            lock_for = max(lock_for, seconds)
        attempts_left = min(attempts_left, max(0, threshold - failures))
        key = _stored_key(db, scope, key)
        db.execute(
            "INSERT INTO login_attempts (scope, key, failures, locked_until, last_failure_at) "
            "VALUES (?, ?, ?, ?, ?) ON CONFLICT(scope, key) DO UPDATE SET "
            "failures = excluded.failures, locked_until = excluded.locked_until, "
            "last_failure_at = excluded.last_failure_at",
            (scope, key, failures, locked_until, t),
        )
    db.commit()
    return attempts_left, lock_for


def clear_failures(db: sqlite3.Connection, keys: list[tuple[str, str]]) -> None:
    for scope, key in keys:
        db.execute("DELETE FROM login_attempts WHERE scope = ? AND key = ?",
                   (scope, _stored_key(db, scope, key)))
