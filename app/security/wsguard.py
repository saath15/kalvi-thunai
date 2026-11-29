"""Who may open the voice socket, and how much it may do. Used by app/ws.py.

- Same site only (the Origin header, when a browser sends one, must be this server).
- A signed-in student gets the full socket: one at a time (a newer one closes the older), 20
  minutes per connection, closed after 5 idle minutes, and a daily cap on speech seconds.
- The browser sends a ping every 5 seconds; 15 silent seconds mean the page is gone and the
  session is closed, so nothing keeps listening, speaking or spending.
- Without a session the socket is only for spoken sign-up: short, speech-to-text only (no lessons,
  no spoken lines), few per address and a small shared daily cap. Nothing else costs money.
- Message size and rate limits for everyone.
KT_WS_ALLOW_ANON=1 gives anonymous sockets full access. It is for tests and local scripts only and
must never be set on a server.
"""

from __future__ import annotations

import os
import time
from typing import Any, Awaitable, Callable, Optional
from urllib.parse import urlsplit

from ..auth import security as auth_security
from .limits import take_daily
from .ratelimit import SlidingWindowLimiter

MAX_TEXT = 16 * 1024
MAX_BINARY = 64 * 1024
PCM_BYTES_PER_S = 32000  # 16 kHz, 16 bit, mono
AUDIO_BURST_S = 12  # audio buffered during a reconnect arrives at once
AUDIO_REFILL = 2.0  # then at most twice real time
TEXT_BURST = 120
TEXT_REFILL_PER_S = 20.0
SESSION_S = 20 * 60
IDLE_S = 5 * 60
HEARTBEAT_S = 15
ANON_SESSION_S = 150
ANON_PER_ADDRESS_PER_10_MIN = 12
STT_CHARGE_S = 5  # speech seconds are counted in steps of this size
ANON_ALLOWED = {"ping", "profile", "start", "stop", "mode", "vad", "playback", "barge_in", "screen"}

# close codes (4000-4999 are for applications)
SESSION_OVER, BAD_ORIGIN, IDLE, REPLACED, TOO_BIG, TOO_FAST, NOT_SIGNED_IN, HEARTBEAT_LOST = (
    4000, 4403, 4408, 4409, 4413, 4429, 4401, 4411)
REASONS = {SESSION_OVER: "session_over", IDLE: "idle", REPLACED: "replaced", TOO_BIG: "too_big",
           TOO_FAST: "too_fast", NOT_SIGNED_IN: "sign_in_required", HEARTBEAT_LOST: "heartbeat_lost"}

_active: dict[int, Callable[[], Awaitable[None]]] = {}
_anon_opens = SlidingWindowLimiter()


class Bucket:
    def __init__(self, burst: float, per_second: float, clock: Callable[[], float]) -> None:
        self.burst, self.rate, self.clock = burst, per_second, clock
        self.level, self.at = burst, clock()

    def take(self, amount: float) -> bool:
        now = self.clock()
        self.level = min(self.burst, self.level + (now - self.at) * self.rate)
        self.at = now
        if amount > self.level:
            return False
        self.level -= amount
        return True


def origin_ok(headers: Any) -> bool:
    origin = (headers.get("origin") or "").strip().rstrip("/").lower()
    if not origin:
        return True  # not a browser (tests, scripts); browsers always send it on a socket
    if origin in auth_security._allowed_extra_origins():
        return True
    forwarded = headers.get("x-forwarded-host")
    host = (forwarded.split(",")[0] if forwarded else headers.get("host", "")).strip().lower()
    parts = urlsplit(origin)
    return parts.scheme in ("http", "https") and bool(parts.netloc) and parts.netloc == host


class SocketGuard:
    def __init__(self, settings: Any, student: Any, token: Optional[str], address: str,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.settings, self.student, self.token, self.address = settings, student, token, address
        self.clock = clock
        self.full = student is not None or os.environ.get("KT_WS_ALLOW_ANON") == "1"
        self.started = self.active_at = clock()
        self.limit_s = SESSION_S if self.full else ANON_SESSION_S
        self.audio = Bucket(AUDIO_BURST_S * PCM_BYTES_PER_S, AUDIO_REFILL * PCM_BYTES_PER_S, clock)
        self.text = Bucket(TEXT_BURST, TEXT_REFILL_PER_S, clock)
        self._uncharged = 0
        self.refusal = "daily_limit"  # the code shown when charge_speech says no
        self._closer: Optional[Callable[[], Awaitable[None]]] = None

    # ---- one session per student ---------------------------------------------------------
    async def register(self, close_older: Callable[[], Awaitable[None]]) -> None:
        if self.student is None:
            return
        older = _active.get(self.student.id)
        _active[self.student.id] = self._closer = close_older
        if older is not None:
            try:
                await older()
            except Exception:  # noqa: BLE001 - the old socket may already be gone
                pass

    def release(self) -> None:
        if self.student is not None and _active.get(self.student.id) is self._closer:
            _active.pop(self.student.id, None)

    # ---- per message ---------------------------------------------------------------------
    def time_left(self) -> tuple[float, int]:
        """How long to wait for the next message, and the close code if nothing comes."""
        now = self.clock()
        left, code = min((HEARTBEAT_S, HEARTBEAT_LOST), (self.limit_s - (now - self.started), SESSION_OVER),
                         (IDLE_S - (now - self.active_at), IDLE), key=lambda wait: wait[0])
        return max(0.01, left), code

    def check(self, message: dict) -> Optional[int]:
        """None when the message is acceptable, else the close code."""
        now = self.clock()
        if now - self.started > self.limit_s:
            return SESSION_OVER
        text = message.get("text")
        heartbeat = text is not None and len(text) < 40 and '"ping"' in text
        if not heartbeat:
            self.active_at = now
        elif now - self.active_at > IDLE_S:
            return IDLE  # only heartbeats for five minutes: nobody is there
        data = message.get("bytes")
        if data is not None:
            if len(data) > MAX_BINARY:
                return TOO_BIG
            return None if self.audio.take(len(data)) else TOO_FAST
        if text is not None:
            if len(text.encode("utf-8", "ignore")) > MAX_TEXT:
                return TOO_BIG
            return None if self.text.take(1) else TOO_FAST
        return None

    def allows(self, kind: Any, payload: dict) -> bool:
        if self.full:
            return True
        if kind not in ANON_ALLOWED:
            return False
        return not (kind in ("start", "mode") and payload.get("mode") not in (None, "answer"))

    def still_signed_in(self) -> bool:
        """False once the student logged out or the session expired."""
        if self.student is None:
            return True
        from ..brain.host import student_from_cookie

        now_is = student_from_cookie(self.settings, self.token)
        return now_is is not None and now_is.id == self.student.id

    def charge_speech(self, size: int) -> bool:
        """Count audio that is being transcribed. False when today's speech allowance is used up."""
        self._uncharged += size
        step = STT_CHARGE_S * PCM_BYTES_PER_S
        if self._uncharged < step:
            return True
        steps, self._uncharged = divmod(self._uncharged, step)
        self.refusal = "daily_limit"
        from .. import provider
        from .limits import take_deployment

        if provider.gemini_active() and not take_deployment(self.settings, "speech_s", steps * STT_CHARGE_S):
            self.refusal = "voice_resting"  # the deployment's Gemini listening for today is used up
            return False
        if self.student is not None:
            key, cap = f"p{self.student.id}", self.settings.daily_stt_seconds
        elif not self.full:
            key, cap = "anonymous", self.settings.daily_anon_stt_seconds
        else:
            return True
        from .. import db

        db.ensure_migrated(self.settings.db_file)
        conn = db.connect(self.settings.db_file)
        try:
            return take_daily(conn, "stt_s", key, cap, steps * STT_CHARGE_S)
        finally:
            conn.close()


def admit(headers: Any, cookies: Any, client_host: str, settings: Any) -> tuple[Optional[SocketGuard], int]:
    """(guard, 0) to accept the handshake, or (None, close code) to refuse it."""
    if not origin_ok(headers):
        return None, BAD_ORIGIN
    from ..brain.host import student_from_cookie

    token = cookies.get(auth_security.SESSION_COOKIE)
    student = student_from_cookie(settings, token)
    guard = SocketGuard(settings, student, token, client_host)
    if not guard.full:
        ok, _ = _anon_opens.hit(f"ws:{client_host}", ANON_PER_ADDRESS_PER_10_MIN, 600)
        if not ok:
            return None, TOO_FAST
    return guard, 0


def reset() -> None:
    """Forget open sockets and anonymous counters (tests)."""
    _active.clear()
    _anon_opens.reset()
