"""Which AI provider a request may use, decided on the server for every request.

Gemini (live voice, speech, listening and text) is used only
  - on the hosted evaluation prototype (KT_EVALUATION=1), for a browser that confirmed the person
    is 18 or older (app/evaluation), or
  - on this computer, for the owner's own testing (KT_GEMINI_ADULT_TEST=1, a loopback browser,
    nothing proxying),
and never when KT_VOICE_PROVIDER=sarvam or without a GEMINI_API_KEY. Everyone else gets the
Sarvam path. Google's API terms bar services aimed at or likely used by under-18s, so there is no
switch that opens Gemini to students; users in the UK and EEA also require the paid tier.

The decision travels with the request in a context variable, which the text client reads
(app/book/llm.py). It is False unless a gate set it.
"""

from __future__ import annotations

import contextvars
import logging
import os
import threading
from contextvars import ContextVar
from http.cookies import SimpleCookie
from typing import Any, Callable, Mapping

from . import evaluation

log = logging.getLogger("kt.provider")

LOOPBACK = {"127.0.0.1", "::1"}
PROXY_HEADERS = ("x-forwarded-for", "x-forwarded-host", "x-forwarded-proto", "forwarded",
                 "tailscale-user-login")

_gemini: ContextVar[bool] = ContextVar("kt_use_gemini", default=False)


def chosen() -> str:
    return "sarvam" if os.environ.get("KT_VOICE_PROVIDER", "").strip().lower() == "sarvam" else "gemini"


def owner_testing(headers: Mapping[str, str], client_host: str) -> bool:
    """The owner at this computer with the test switch on."""
    if os.environ.get("KT_GEMINI_ADULT_TEST") != "1" or client_host not in LOOPBACK:
        return False
    if any(headers.get(h) for h in PROXY_HEADERS):
        return False  # something is proxying: the caller may be far away
    host = (headers.get("host") or "").split(":")[0].strip("[]").lower()
    return host in ("localhost", "127.0.0.1", "::1")


def adult_evaluator(cookies: Mapping[str, str], settings: Any) -> bool:
    """The hosted prototype, and this browser passed the 18+ gate."""
    if not evaluation.enabled():
        return False
    token = cookies.get(evaluation.ADULT_COOKIE)
    if not token:
        return False
    from . import db

    try:
        db.ensure_migrated(settings.db_file)
        conn = db.connect(settings.db_file)
        try:
            return evaluation.adult_confirmed_token(conn, token)
        finally:
            conn.close()
    except Exception:  # noqa: BLE001 - when in doubt, no
        log.warning("adult confirmation could not be checked", exc_info=True)
        return False


def gemini_allowed(headers: Mapping[str, str], client_host: str, cookies: Mapping[str, str],
                   settings: Any) -> bool:
    if chosen() != "gemini" or not settings.gemini_api_key:
        return False
    return owner_testing(headers, client_host) or adult_evaluator(cookies, settings)


def deployment_provider(settings: Any) -> str:
    """The provider this build speaks and thinks with, for what the screen says about keys and demo
    mode: Gemini on the evaluation prototype (or in a request already allowed to use it) when it is
    chosen and has its key; otherwise Sarvam. It opens nothing: the gate above decides each request."""
    if chosen() == "gemini" and settings.gemini_api_key and (evaluation.enabled() or gemini_active()):
        return "gemini"
    return "sarvam"


def use_gemini(allowed: bool) -> None:
    """Set for the current request or socket (and everything it starts)."""
    _gemini.set(bool(allowed))


def gemini_active() -> bool:
    return _gemini.get()


def start_thread(target: Callable[[], Any], *, name: str) -> threading.Thread:
    """A daemon thread that keeps this request's provider decision.

    asyncio.to_thread and tasks copy context variables; threading.Thread and executors do not,
    so a model call made there would silently fall back to the other provider."""
    thread = threading.Thread(target=contextvars.copy_context().run, args=(target,), name=name,
                              daemon=True)
    thread.start()
    return thread


def submit(pool: Any, fn: Callable[..., Any], *args: Any, **kw: Any) -> Any:
    """pool.submit(fn, ...) with this request's provider decision carried into the worker."""
    return pool.submit(contextvars.copy_context().run, fn, *args, **kw)


class ProviderMiddleware:
    """Decides the provider once for each HTTP API request."""

    def __init__(self, app: Any, settings: Any) -> None:
        self.app, self.settings = app, settings

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope["type"] != "http" or not scope.get("path", "").startswith("/api/"):
            return await self.app(scope, receive, send)
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        jar: SimpleCookie = SimpleCookie()
        try:
            jar.load(headers.get("cookie", ""))
        except Exception:  # noqa: BLE001 - an unreadable cookie header means no confirmation
            jar = SimpleCookie()
        cookies = {k: m.value for k, m in jar.items()}
        client = (scope.get("client") or ("unknown", 0))[0]
        token = _gemini.set(gemini_allowed(headers, client, cookies, self.settings))
        try:
            await self.app(scope, receive, send)
        finally:
            _gemini.reset(token)
