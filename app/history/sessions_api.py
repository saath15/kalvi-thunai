"""Sessions routes (docs/api-sessions.md): signed-in student, own sessions only."""

from __future__ import annotations

import sqlite3
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from ..auth import security
from ..auth.context import get_current_profile, get_db
from ..auth.errors import ApiError
from ..auth.store import Profile
from ..reports.catalog import get_catalog
from . import sessions as S
from .store import HistoryStore

router = APIRouter(dependencies=[Depends(security.check_origin)])


def _err(exc: S.SessionError) -> ApiError:
    if exc.code == "not_found":
        return ApiError(404, "not_found", str(exc), "இந்த உரையாடல் இல்லை.")
    return ApiError(422, "invalid", str(exc), "சில விவரங்கள் சரியாக இல்லை.")


class SessionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Optional[str] = Field(default=None, min_length=1, max_length=60)
    pinned: Optional[bool] = None


@router.get("/api/sessions")
def list_sessions(query: Optional[str] = Query(None, max_length=200),
                  subject: Optional[str] = Query(None, max_length=30),
                  from_: Optional[str] = Query(None, alias="from", max_length=10),
                  cursor: Optional[str] = Query(None, max_length=40),
                  limit: int = Query(20, ge=1, le=50),
                  profile: Profile = Depends(get_current_profile),
                  db: sqlite3.Connection = Depends(get_db)) -> dict:
    HistoryStore(db).prune()  # 12-month history and 30-day audio retention
    try:
        return S.list_sessions(db, profile.id, query=query, subject=subject, start=from_,
                               cursor=cursor, limit=limit)
    except S.SessionError as exc:
        raise _err(exc) from None


@router.post("/api/sessions/new")
def new_session(profile: Profile = Depends(get_current_profile),
                db: sqlite3.Connection = Depends(get_db)) -> dict:
    S.request_new(db, profile.id)
    return {"ok": True}


@router.get("/api/sessions/turns/{turn_id}/audio")
def turn_audio(turn_id: int, profile: Profile = Depends(get_current_profile),
               db: sqlite3.Connection = Depends(get_db)) -> Response:
    found = S.turn_audio(db, profile.id, turn_id)
    if found is None:
        raise ApiError(404, "not_found", "No audio for that turn.", "ஒலி இல்லை.")
    mime, data = found
    return Response(content=data, media_type=mime,
                    headers={"Cache-Control": "private, max-age=3600", "Content-Disposition": "inline"})


@router.get("/api/sessions/{session_id}")
def get_session(session_id: int, request: Request, profile: Profile = Depends(get_current_profile),
                db: sqlite3.Connection = Depends(get_db)) -> dict:
    try:
        return S.get_session(db, profile.id, session_id, get_catalog(request.app.state.settings.data_dir))
    except S.SessionError as exc:
        raise _err(exc) from None


@router.get("/api/sessions/{session_id}/turns")
def session_turns(session_id: int, since: int = Query(0, ge=0),
                  profile: Profile = Depends(get_current_profile),
                  db: sqlite3.Connection = Depends(get_db)) -> dict:
    try:
        return S.turns_since(db, profile.id, session_id, since)
    except S.SessionError as exc:
        raise _err(exc) from None


@router.patch("/api/sessions/{session_id}")
def patch_session(session_id: int, body: SessionPatch, profile: Profile = Depends(get_current_profile),
                  db: sqlite3.Connection = Depends(get_db)) -> dict:
    try:
        return S.update_session(db, profile.id, session_id, body.model_dump(exclude_unset=True))
    except S.SessionError as exc:
        raise _err(exc) from None


@router.delete("/api/sessions/{session_id}")
def delete_session(session_id: int, profile: Profile = Depends(get_current_profile),
                   db: sqlite3.Connection = Depends(get_db)) -> dict:
    if not HistoryStore(db).delete_session(profile.id, session_id):
        raise ApiError(404, "not_found", "No such session.", "இந்த உரையாடல் இல்லை.")
    return {"deleted": session_id}


@router.post("/api/sessions/{session_id}/resume")
def resume_session(session_id: int, profile: Profile = Depends(get_current_profile),
                   db: sqlite3.Connection = Depends(get_db)) -> dict:
    try:
        S.request_resume(db, profile.id, session_id)
    except S.SessionError as exc:
        raise _err(exc) from None
    return {"ok": True, "session_id": session_id}
