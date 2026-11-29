"""Family profiles, sign-up, login, parent PIN, spoken onboarding and the admin identity.

    from app.auth import init_auth
    init_auth(app, settings)   # migrations, error handler, routes

Other routers use app.auth.context (get_current_profile, profile_prompt_context).
"""

from __future__ import annotations

from fastapi import FastAPI

from .. import db
from .errors import ApiError, api_error_handler


def init_auth(app: FastAPI, settings) -> None:
    db.migrate(settings.db_file)
    app.add_exception_handler(ApiError, api_error_handler)
    from .routes import router

    app.include_router(router)
