"""FastAPI app factory.

Run it with:  uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000
There is deliberately no module-level `app`, so importing this module never reads .env.
"""

from __future__ import annotations

import logging
import mimetypes
import os
import threading
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, Request, WebSocket
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__, usage
from .auth import init_auth
from .auth.context import get_current_admin
from .book import embed
from .book import index as book_index
from .book.api import router as book_router
from .config import ROOT, Settings, load_settings
from . import provider
from .provider import ProviderMiddleware
from .voice.clips_api import router as clips_router
from . import evaluation
from .evaluation.api import router as evaluation_router
from .explain.api import router as explain_router
from .history.api import router as history_router
from .history.sessions_api import router as sessions_router
from .pages.api import router as pages_router
from .book.figures_api import router as figures_router
from .practice.api import router as practice_router
from .reports.api import router as reports_router
from .security import install as install_security
from .security.limits import ai_guard
from .voice.router_api import router as voice_command_router
from .ws import handle_audio_socket

STATIC_DIR = ROOT / "static"
# The React app (frontend/, built by `npm run build` or the Dockerfile's node stage).
FRONTEND_DIST = ROOT / "frontend" / "dist"

# Paths the single-page app must never shadow: the API, health, book routes, socket, old page.
_BACKEND_PREFIXES = ("api", "health", "topics", "search", "doubt", "ws", "static", "docs", "redoc", "openapi.json")

# Windows' registry can map these wrongly; the voice engine's VAD files need the right types.
mimetypes.add_type("application/javascript", ".mjs")
mimetypes.add_type("application/wasm", ".wasm")


class DemoToggle(BaseModel):
    on: bool


def create_app(settings: Optional[Settings] = None, frontend_dist: Optional[Path] = None) -> FastAPI:
    settings = settings or load_settings(load_dotenv_file=True)
    dist = Path(frontend_dist) if frontend_dist is not None else FRONTEND_DIST
    # The API docs list every route, so they are off unless KT_DEBUG=1 (local development).
    docs = {} if os.environ.get("KT_DEBUG") == "1" else {"docs_url": None, "redoc_url": None, "openapi_url": None}
    app = FastAPI(title="Kalvi Thunai", version=__version__, **docs)
    app.state.settings = settings
    app.state.demo_override = None  # set by the demo switch (admin only)
    app.state.usage = usage.configure(settings.log_dir, settings.sarvam_budget_inr)
    app.add_middleware(ProviderMiddleware, settings=settings)  # which AI provider this request may use
    from .book import llm
    from .security.limits import take_deployment

    llm.set_serve_cap(lambda: take_deployment(settings, "ai"))  # the deployment's daily Gemini text total
    install_security(app, settings)  # headers, request ids, body limit, safe 500s

    def demo_mode() -> bool:
        return settings.effective_demo(app.state.demo_override, provider.deployment_provider(settings))

    def features() -> dict:
        """What the public screen needs to know, with no provider names or key values."""
        ready = settings.keys[provider.deployment_provider(settings)]
        return {
            "demo_mode": demo_mode(),
            "keys": {"voice": ready, "ai": ready},
            "voice_choice": ready and provider.deployment_provider(settings) == "gemini",
            "budget_exhausted": usage.get_meter().over_budget,  # the UI shows a small notice
        }

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}  # public: nothing else, not even a version

    @app.get("/api/features")
    def public_features() -> dict:
        return features()

    @app.get("/api/admin/status")
    def admin_status(_admin=Depends(get_current_admin)) -> dict:
        return {"status": "ok", "version": __version__, "demo_mode": demo_mode(),
                "keys": settings.keys,  # booleans only, never key values
                "usage": usage.get_meter().totals()}

    @app.post("/api/admin/demo-mode")
    def set_demo_mode(toggle: DemoToggle, _admin=Depends(get_current_admin)) -> dict:
        app.state.demo_override = toggle.on  # a global switch: only the admin may flip it
        return features()

    if os.environ.get("KT_NO_WARMUP") != "1":
        _warm_search(settings.data_dir)
        _warm_voice(settings)

    init_auth(app, settings)  # migrations + /api/profiles, /api/login, /api/me, /api/admin/...
    app.include_router(usage.admin_router())  # GET /api/admin/usage (admin session)
    app.include_router(book_router, prefix="/api")  # /api/topics, /api/search, /api/doubt (signed in)
    # The two paid AI routers also get the per-student limit and daily cap.
    app.include_router(voice_command_router, dependencies=[Depends(ai_guard("voice_command", 30))])
    app.include_router(explain_router, dependencies=[Depends(ai_guard("explain", 20))])
    app.include_router(pages_router)  # /api/todos, /api/coach, /api/notes, /api/family/settings
    app.include_router(sessions_router)  # /api/sessions (history as chats)
    app.include_router(history_router)  # /api/history (student), /api/family/history (parent)
    app.include_router(reports_router)  # /api/reports/me, /api/progress/me, /api/family/reports, /report/print
    app.include_router(figures_router)  # /api/figures (signed in): book figures built locally
    app.include_router(clips_router)  # /api/clips/hello (signed in)
    app.include_router(practice_router)  # /api/exercises, /api/quiz, /api/quiz/answer (signed in, no LLM)

    app.include_router(evaluation_router)  # /api/evaluation*, /robots.txt (KT_EVALUATION=1)

    @app.websocket("/ws")
    async def audio_socket(ws: WebSocket) -> None:
        if not evaluation.socket_allowed(ws, settings.db_file):  # evaluation: adults only
            await ws.close(code=4403)
            return
        await handle_audio_socket(ws, settings, demo_mode)

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    if (dist / "index.html").is_file():
        _mount_spa(app, dist.resolve())
    else:
        # No React build yet (plain `uvicorn` without `npm run build`): the P0 page still works.
        @app.get("/", include_in_schema=False)
        def index() -> FileResponse:
            return FileResponse(STATIC_DIR / "index.html")

    return app


def _warm_voice(settings: Settings) -> None:
    """Load the live voice library before the first tap: importing it takes seconds."""
    if provider.chosen() != "gemini" or not settings.gemini_api_key:
        return

    def work() -> None:
        try:
            from google import genai  # noqa: F401
        except ImportError:
            logging.getLogger("kt").warning("google-genai is not installed: the live voice cannot start")

    threading.Thread(target=work, name="warm-voice", daemon=True).start()


def _warm_search(data_dir: Path) -> None:
    """Build the search index and load its model on a side thread, so no student waits for it."""
    book_index.serve_without_waiting()

    def work() -> None:
        try:
            r = book_index.get_retriever(data_dir)
            if r is not None:
                embed.warm_in_background(r.model)
        except Exception:  # noqa: BLE001 - search reports its own state later
            logging.getLogger("kt").warning("search warm-up failed", exc_info=True)

    threading.Thread(target=work, name="warm-search", daemon=True).start()


def _mount_spa(app: FastAPI, dist: Path) -> None:
    """Serve frontend/dist at / with an SPA fallback.

    The fallback is a 404 handler, not a catch-all route, so it never shadows a route that is
    added later (by another router or a test). Backend paths keep their normal JSON 404.
    """
    page = (dist / "index.html").read_text(encoding="utf-8")
    no_cache = {"Cache-Control": "no-cache"}

    def app_page(request: Request) -> HTMLResponse:
        # the page carries this request's CSP nonce, so it must never be cached
        nonce = getattr(request.state, "csp_nonce", "")
        html = page.replace("__CSP_NONCE__", nonce)
        if evaluation.enabled():  # never indexed while it is an evaluation prototype
            html = html.replace("<head>", '<head><meta name="robots" content="noindex, nofollow, noarchive">', 1)
        return HTMLResponse(html, headers=no_cache)

    @app.get("/", include_in_schema=False)
    def spa_index(request: Request) -> HTMLResponse:
        return app_page(request)

    @app.exception_handler(StarletteHTTPException)
    async def spa_fallback(request: Request, exc: StarletteHTTPException):
        path = request.url.path.lstrip("/")
        first = path.split("/", 1)[0]
        if exc.status_code == 404 and request.method in ("GET", "HEAD") and first not in _BACKEND_PREFIXES:
            candidate = (dist / path).resolve()
            if candidate.is_file() and candidate.is_relative_to(dist):
                immutable = path.startswith("assets/")
                return FileResponse(candidate, headers={"Cache-Control": "public, max-age=31536000, immutable"} if immutable else None)
            if "." not in path.rsplit("/", 1)[-1]:  # a client route, not a missing file
                return app_page(request)
        return await http_exception_handler(request, exc)
