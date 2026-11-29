"""Pure-ASGI middleware: request id, security headers, request body size limit, safe 500s.

No BaseHTTPMiddleware: it buffers streams and has had edge cases with websockets. WebSocket
scopes are passed through untouched here (the socket has its own checks in app/ws.py).
"""

from __future__ import annotations

import json
import logging
import os
import secrets
from typing import Any, Awaitable, Callable, Optional

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

log = logging.getLogger("kt.security")

MAX_BODY_BYTES = 256 * 1024  # every JSON endpoint here takes small bodies; there are no uploads

# Script and connect stay on our own origin. 'wasm-unsafe-eval' is for the vendored VAD's WASM
# (not eval of strings). Fonts may come from Google Fonts; the page works with them blocked.
_CSP_BASE = {
    "default-src": "'self'",
    "script-src": "'self' 'wasm-unsafe-eval'",
    "style-src": "'self' https://fonts.googleapis.com",
    "style-src-attr": "'unsafe-inline'",  # style="" attributes only, no <style> blocks
    "font-src": "'self' https://fonts.gstatic.com",
    "img-src": "'self' data: blob:",
    "media-src": "'self' blob: data:",
    "connect-src": "'self'",
    "worker-src": "'self' blob:",
    "frame-ancestors": "'none'",
    "base-uri": "'self'",
    "form-action": "'self'",
    "object-src": "'none'",
}
# The printable report is server-rendered HTML with its own <style> block and no script at all.
_PRINT_PATHS = ("/report/print",)


def content_security_policy(path: str, host: Optional[str] = None, nonce: Optional[str] = None) -> str:
    csp = dict(_CSP_BASE)
    if nonce and not path.startswith(_PRINT_PATHS):
        # <style> tags need this request's nonce; style="" attributes stay allowed by style-src-attr.
        csp["style-src-elem"] = f"{_CSP_BASE['style-src']} 'nonce-{nonce}'"
    if path.startswith(_PRINT_PATHS):
        csp["style-src"] = "'self' 'unsafe-inline'"
        csp["script-src"] = "'none'"
    if host and path not in _PRINT_PATHS:
        # Older Safari does not treat 'self' as covering ws:/wss: for the voice socket.
        csp["connect-src"] = f"'self' ws://{host} wss://{host}"
    return "; ".join(f"{k} {v}" for k, v in csp.items())


def _security_headers(path: str, host: Optional[str], https: bool,
                      nonce: Optional[str] = None) -> list[tuple[bytes, bytes]]:
    headers = {
        "content-security-policy": content_security_policy(path, host, nonce),
        "x-content-type-options": "nosniff",
        "referrer-policy": "same-origin",
        "permissions-policy": "microphone=(self), camera=(), geolocation=(), payment=(), usb=()",
        "x-frame-options": "DENY",
        "cross-origin-opener-policy": "same-origin",
        "cross-origin-resource-policy": "same-origin",
    }
    if https:
        headers["strict-transport-security"] = "max-age=31536000; includeSubDomains"
    if os.environ.get("KT_EVALUATION", "").strip() == "1":  # evaluation prototype: never indexed
        headers["x-robots-tag"] = "noindex, nofollow, noarchive"
    return [(k.encode(), v.encode()) for k, v in headers.items()]


def _header(scope: dict, name: bytes) -> Optional[str]:
    for k, v in scope.get("headers", []):
        if k == name:
            return v.decode("latin-1")
    return None


class SecurityMiddleware:
    def __init__(self, app: Callable[..., Awaitable[Any]], max_body: int = MAX_BODY_BYTES) -> None:
        self.app = app
        self.max_body = max_body

    async def __call__(self, scope: dict, receive: Callable, send: Callable) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = secrets.token_hex(6)
        nonce = secrets.token_urlsafe(16)
        state = scope.setdefault("state", {})
        state["request_id"], state["csp_nonce"] = request_id, nonce
        path = scope.get("path", "")
        host = _header(scope, b"host")
        https = scope.get("scheme") == "https" or (_header(scope, b"x-forwarded-proto") or "").lower() == "https"

        length = _header(scope, b"content-length")
        if length is not None and length.isdigit() and int(length) > self.max_body:
            await self._reject(send, 413, "too_large", "That request is too big.", request_id)
            return

        received = 0

        async def limited_receive() -> dict:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_body:
                    raise _BodyTooLarge()
            return message

        started = False

        async def wrapped_send(message: dict) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = [(k, v) for k, v in message.get("headers", [])
                           if k.lower() not in (b"server", b"x-powered-by")]
                headers += _security_headers(path, host, https, nonce)
                headers.append((b"x-request-id", request_id.encode()))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, limited_receive, wrapped_send)
        except _BodyTooLarge:
            if not started:
                await self._reject(send, 413, "too_large", "That request is too big.", request_id)
        except Exception:  # noqa: BLE001 - last line of defence: never leak a traceback
            log.exception("unhandled error, request_id=%s path=%s", request_id, path)
            if not started:
                await self._reject(send, 500, "internal",
                                   "Something went wrong. Please try again.", request_id)

    async def _reject(self, send: Callable, status: int, code: str, message: str, request_id: str) -> None:
        body = json.dumps({"error": code, "message": message, "request_id": request_id}).encode()
        headers = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                   (b"x-request-id", request_id.encode()), (b"cache-control", b"no-store")]
        headers += _security_headers("", None, False)
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": body})


class _BodyTooLarge(Exception):
    pass


def install(app: FastAPI, settings: Any = None) -> None:
    """Add the security middleware and the generic exception handler to `app`."""
    app.add_middleware(SecurityMiddleware)

    @app.exception_handler(Exception)
    async def _generic(request: Request, exc: Exception) -> JSONResponse:  # pragma: no cover - the
        # ServerErrorMiddleware path; SecurityMiddleware normally catches first
        rid = getattr(request.state, "request_id", secrets.token_hex(6))
        log.error("unhandled error, request_id=%s type=%s", rid, type(exc).__name__)
        return JSONResponse({"error": "internal", "message": "Something went wrong. Please try again.",
                             "request_id": rid}, status_code=500)
