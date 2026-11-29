"""In-memory sliding-window rate limits for routes, keyed by profile or by anonymised client.

Use the dependency:  Depends(rate_limit("voice_command", limit=30, window_s=60))
A refused request gets HTTP 429 with a Retry-After header. The key is an HMAC of the signed-in
session cookie, or of the client IP when there is none, under a per-boot secret, so neither a raw
IP nor a cookie value is ever held or logged. (The login lockouts in app/auth are separate and
persistent; daily per-profile caps that must survive a restart belong in the database.)
"""

from __future__ import annotations

import hashlib
import hmac
import math
import os
import secrets
import time
from collections import defaultdict, deque
from typing import Callable, Optional

from fastapi import HTTPException, Request

_SECRET = secrets.token_bytes(32)  # new every boot: keys are only meaningful within one run
_SESSION_COOKIES = ("kt_session", "kt_parent", "kt_admin")


class SlidingWindowLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def hit(self, key: str, limit: int, window_s: float) -> tuple[bool, float]:
        """Record one request. Returns (allowed, retry_after_seconds)."""
        now = self.clock()
        q = self._hits[key]
        while q and q[0] <= now - window_s:
            q.popleft()
        if len(q) >= limit:
            return False, max(0.0, q[0] + window_s - now)
        q.append(now)
        return True, 0.0

    def reset(self) -> None:
        self._hits.clear()


default_limiter = SlidingWindowLimiter()


def client_ip(request: Request) -> str:
    """The caller's address. X-Forwarded-For is trusted only when KT_TRUST_PROXY=1 (set it on the
    server behind a reverse proxy, never otherwise: anyone can send that header)."""
    if os.environ.get("KT_TRUST_PROXY") == "1":
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def client_key(request: Request) -> str:
    """An anonymised key: the session if there is one (so a profile has its own budget), else the IP."""
    for name in _SESSION_COOKIES:
        value = request.cookies.get(name)
        if value:
            raw = f"s:{value}"
            break
    else:
        raw = f"ip:{client_ip(request)}"
    return hmac.new(_SECRET, raw.encode(), hashlib.sha256).hexdigest()[:16]


def rate_limit(name: str, limit: int, window_s: float, limiter: Optional[SlidingWindowLimiter] = None):
    """A FastAPI dependency that limits `name` to `limit` requests per `window_s` seconds per caller.

    It also applies a per-IP ceiling at 3x the limit, so opening many sessions from one address
    does not multiply the budget."""

    async def dependency(request: Request) -> None:
        lim = limiter or default_limiter
        for key, cap in ((f"{name}:{client_key(request)}", limit),
                         (f"{name}:ip:{hmac.new(_SECRET, client_ip(request).encode(), hashlib.sha256).hexdigest()[:16]}",
                          limit * 3)):
            ok, retry = lim.hit(key, cap, window_s)
            if not ok:
                seconds = max(1, math.ceil(retry))
                raise HTTPException(
                    status_code=429,
                    detail={"error": "rate_limited", "message": "Too many requests. Please wait a moment.",
                            "retry_after": seconds},
                    headers={"Retry-After": str(seconds)},
                )

    return dependency
