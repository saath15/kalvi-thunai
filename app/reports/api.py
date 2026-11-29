"""Report routes. See docs/api-reports.md.

GET /api/reports/me?period=week|month|all   signed-in student's report (JSON)
GET /api/reports/me/summary-text?period=     short spoken summary in the talk language
GET /api/progress/me                         mastery map per topic and idea
GET /api/progress/subjects                   recent units per subject with progress (docs/api-home.md)
GET /api/progress/charts                     the Home page's simple charts (docs/api-home.md)
GET /api/family/reports?period=              parent view: one block per child (parent cookie)
GET /report/print?period=                    print-friendly HTML (browser Save as PDF)
"""

from __future__ import annotations

import sqlite3
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse

from ..auth import security, store as auth_store
from ..auth.context import get_current_profile, get_db, optional_profile, require_parent
from ..auth.store import Profile
from . import build, home, printable
from .catalog import get_catalog

router = APIRouter()
Period = Literal["week", "month", "all"]


def _catalog(request: Request):
    return get_catalog(request.app.state.settings.data_dir)


@router.get("/api/reports/me")
def my_report(request: Request, period: Period = Query("week"),
              profile: Profile = Depends(get_current_profile),
              db: sqlite3.Connection = Depends(get_db)) -> dict:
    return build.build_report(db, profile, period, _catalog(request))


@router.get("/api/reports/me/summary-text")
def my_summary_text(request: Request, period: Period = Query("week"),
                    profile: Profile = Depends(get_current_profile),
                    db: sqlite3.Connection = Depends(get_db)) -> dict:
    report = build.build_report(db, profile, period, _catalog(request))
    return {"period": period, "talk_language": profile.talk_language,
            "text": build.summary_text(report), "source": "template"}


@router.get("/api/progress/me")
def my_progress(request: Request, profile: Profile = Depends(get_current_profile),
                db: sqlite3.Connection = Depends(get_db)) -> dict:
    return build.progress_map(db, profile, _catalog(request))


@router.get("/api/progress/subjects")
def my_subjects(request: Request, profile: Profile = Depends(get_current_profile),
                db: sqlite3.Connection = Depends(get_db)) -> dict:
    return home.subjects_overview(db, profile, request.app.state.settings.data_dir)


@router.get("/api/progress/charts")
def my_charts(request: Request, profile: Profile = Depends(get_current_profile),
              db: sqlite3.Connection = Depends(get_db)) -> dict:
    return home.charts(db, profile, request.app.state.settings.data_dir)


def _parent_family(request: Request, db: sqlite3.Connection) -> Optional[int]:
    token = request.cookies.get(security.PARENT_COOKIE)
    if not token:
        return None
    row = db.execute("SELECT family_id FROM parent_sessions WHERE token_hash = ?",
                     (auth_store.token_hash(token),)).fetchone()
    return int(row["family_id"]) if row else None


@router.get("/api/family/reports")
def family_reports(request: Request, period: Period = Query("week"),
                   _parent: None = Depends(require_parent),
                   db: sqlite3.Connection = Depends(get_db)) -> dict:
    """Each child as their own block, in sign-up order. No ranking or comparison fields."""
    family_id = _parent_family(request, db)
    cat = _catalog(request)
    children = [p for p in auth_store.list_profiles(db) if p.family_id == family_id]
    return {"period": period,
            "children": [{"profile": build.profile_block(p),
                          "report": build.build_report(db, p, period, cat)} for p in children]}


_SIGN_IN_HTML = ("<!doctype html><html lang=\"ta\"><head><meta charset=\"utf-8\"><title>Sign in"
                 "</title></head><body style=\"font-family:sans-serif;background:#fff;padding:24px\">"
                 "<p>Please sign in first. / முதலில் உள்நுழையவும்.</p></body></html>")


@router.get("/report/print", response_class=HTMLResponse, include_in_schema=False)
def print_report(request: Request, period: Period = Query("week"),
                 profile: Optional[Profile] = Depends(optional_profile),
                 db: sqlite3.Connection = Depends(get_db)) -> HTMLResponse:
    if profile is None:
        return HTMLResponse(_SIGN_IN_HTML, status_code=401)
    report = build.build_report(db, profile, period, _catalog(request))
    return HTMLResponse(printable.render(report), headers={"Cache-Control": "no-store"})
