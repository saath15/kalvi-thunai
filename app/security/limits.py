"""Limits for routes that cost money (AI answers, speech) and for reading book content.

Two layers: a short sliding window (per minute, in memory, app/security/ratelimit.py) and a daily
cap per student that survives restarts (table usage_daily). Unauthenticated paid calls (spoken
sign-up) get their own per-address window and one shared daily cap. Days are Indian days.
"""

from __future__ import annotations

import math
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from fastapi import Depends, Request

from ..auth import security as auth_security
from ..auth.context import get_current_profile, get_db
from ..auth.errors import ApiError
from ..auth.store import Profile
from .ratelimit import client_ip, default_limiter

IST = timezone(timedelta(hours=5, minutes=30))


def today(now: float | None = None) -> str:
    return datetime.fromtimestamp(time.time() if now is None else now, IST).date().isoformat()


def used_today(db: sqlite3.Connection, scope: str, key: str, now: float | None = None) -> float:
    row = db.execute("SELECT used FROM usage_daily WHERE day = ? AND scope = ? AND key = ?",
                     (today(now), scope, key)).fetchone()
    return float(row["used"]) if row else 0.0


def take_daily(db: sqlite3.Connection, scope: str, key: str, cap: float, amount: float = 1,
               now: float | None = None) -> bool:
    """Count `amount` against today's cap. False (and nothing counted) when it would exceed it."""
    day = today(now)
    if used_today(db, scope, key, now) + amount > cap:
        return False
    db.execute(
        "INSERT INTO usage_daily (day, scope, key, used) VALUES (?, ?, ?, ?)"
        " ON CONFLICT(day, scope, key) DO UPDATE SET used = used + excluded.used",
        (day, scope, key, amount))
    db.commit()
    return True


DEPLOYMENT = "deployment"


def take_daily_at(db_file: Any, scope: str, key: str, cap: float, amount: float = 1) -> bool:
    """take_daily on its own connection (for the socket and the text client). When in doubt, no."""
    from .. import db

    try:
        db.ensure_migrated(db_file)
        conn = db.connect(db_file)
        try:
            return take_daily(conn, scope, key, cap, amount)
        finally:
            conn.close()
    except Exception:  # noqa: BLE001 - a cap that cannot be checked refuses
        return False


def take_deployment(settings: Any, kind: str, amount: float = 1) -> bool:
    """The whole deployment's daily allowance of Gemini use (KT_DEPLOYMENT_DAILY_*), all students
    together: kind is "speech_s" (seconds listened to), "tts_chars" (characters read out) or
    "ai" (text model calls)."""
    cap = {"speech_s": settings.deployment_daily_speech_seconds,
           "tts_chars": settings.deployment_daily_tts_chars,
           "ai": settings.deployment_daily_ai_calls}[kind]
    return take_daily_at(settings.db_file, f"gemini_{kind}", DEPLOYMENT, cap, amount)


def reading_charge(settings: Any, student: Any):
    """For the Gemini reading voice on one socket: count `chars` against the student's (or the
    shared anonymous) daily allowance and the deployment's. None when allowed, else the code the
    browser is shown: "daily_limit" for the student's own cap, "voice_resting" for the deployment."""
    key = f"p{student.id}" if student is not None else "anonymous"

    def charge(chars: int) -> Optional[str]:
        if not take_daily_at(settings.db_file, "tts_chars", key, settings.daily_tts_chars, chars):
            return "daily_limit"
        if not take_deployment(settings, "tts_chars", chars):
            return "voice_resting"
        return None

    return charge


def _window(key: str, per_minute: int) -> None:
    ok, retry = default_limiter.hit(key, per_minute, 60)
    if not ok:
        seconds = max(1, math.ceil(retry))
        raise ApiError(429, "rate_limited", "Too many requests. Please wait a moment.",
                       "கொஞ்சம் காத்திருந்து மீண்டும் முயற்சிக்கவும்.",
                       headers={"Retry-After": str(seconds)}, retry_after=seconds)


def _daily_refusal() -> ApiError:
    return ApiError(429, "daily_limit", "That is enough for today. Come back tomorrow.",
                    "இன்றைக்கு இது போதும். நாளைக்கு வாருங்கள்.")


def profile_limit(name: str, per_minute: int = 60):
    """A signed-in student, at most `per_minute` calls to `name` a minute."""

    def dependency(profile: Profile = Depends(get_current_profile)) -> Profile:
        _window(f"{name}:p{profile.id}", per_minute)
        return profile

    return dependency


def ai_guard(name: str, per_minute: int = 20):
    """For paid AI routes: same-site only, signed in, per-minute window, daily cap per student."""

    def dependency(request: Request, _origin: None = Depends(auth_security.check_origin),
                   profile: Profile = Depends(get_current_profile),
                   db: sqlite3.Connection = Depends(get_db)) -> Profile:
        _window(f"{name}:p{profile.id}", per_minute)
        if not take_daily(db, "ai", f"p{profile.id}", request.app.state.settings.daily_ai_calls):
            raise _daily_refusal()
        return profile

    return dependency


def anonymous_ai_guard(name: str, per_minute: int = 10):
    """For the one paid call allowed before sign-in (spoken sign-up answers)."""

    def dependency(request: Request, db: sqlite3.Connection = Depends(get_db)) -> None:
        _window(f"{name}:ip:{client_ip(request)}", per_minute)
        if not take_daily(db, "ai", "anonymous", request.app.state.settings.daily_anon_ai_calls):
            raise _daily_refusal()

    return dependency
