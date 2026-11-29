"""History routes (see docs/api-history.md). Always scoped to the signed-in student; the parent
view needs the parent PIN cookie and only shows children of that parent's family."""

from __future__ import annotations

import sqlite3
import time
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel

from ..auth import security
from ..auth import store as auth_store
from ..auth.context import get_current_profile, get_db, require_parent
from ..auth.errors import ApiError
from ..auth.store import Profile
from .memory import recall_text
from .store import HistoryStore

router = APIRouter(dependencies=[Depends(security.check_origin)])
Kind = Literal["lesson", "doubt", "talk", "revision"]
_last_prune = {"t": 0.0}


def _prune(db: sqlite3.Connection) -> None:
    if time.time() - _last_prune["t"] > 3600:
        _last_prune["t"] = time.time()
        HistoryStore(db).prune()


class ClearIn(BaseModel):
    confirm: bool = False


@router.get("/api/history")
def list_history(kind: Optional[Kind] = None, limit: int = Query(20, ge=1, le=100),
                 offset: int = Query(0, ge=0, le=10000),
                 profile: Profile = Depends(get_current_profile),
                 db: sqlite3.Connection = Depends(get_db)) -> dict:
    _prune(db)
    return {"sessions": HistoryStore(db).sessions(profile.id, kind=kind, limit=limit, offset=offset)}


@router.get("/api/history/search")
def search_history(q: str = Query(min_length=1, max_length=200),
                   profile: Profile = Depends(get_current_profile),
                   db: sqlite3.Connection = Depends(get_db)) -> dict:
    return {"results": HistoryStore(db).search(profile.id, q)}


@router.get("/api/history/recall")
def recall(when: Literal["today", "yesterday", "week", "any"] = "any",
           about: Optional[str] = Query(None, max_length=200),
           profile: Profile = Depends(get_current_profile),
           db: sqlite3.Connection = Depends(get_db)) -> dict:
    return recall_text(db, {"id": profile.id, "talk_language": profile.talk_language}, when, about)


@router.get("/api/history/{session_id}")
def get_history(session_id: int, profile: Profile = Depends(get_current_profile),
                db: sqlite3.Connection = Depends(get_db)) -> dict:
    s = HistoryStore(db).session(profile.id, session_id)
    if s is None:
        raise ApiError(404, "not_found", "No such history entry.", "இந்தப் பதிவு இல்லை.")
    return s


@router.delete("/api/history/{session_id}")
def delete_history(session_id: int, profile: Profile = Depends(get_current_profile),
                   db: sqlite3.Connection = Depends(get_db)) -> dict:
    if not HistoryStore(db).delete_session(profile.id, session_id):
        raise ApiError(404, "not_found", "No such history entry.", "இந்தப் பதிவு இல்லை.")
    return {"deleted": session_id}


@router.delete("/api/history")
def clear_history(body: ClearIn, profile: Profile = Depends(get_current_profile),
                  db: sqlite3.Connection = Depends(get_db)) -> dict:
    if not body.confirm:
        raise ApiError(422, "confirm_required", "Send {\"confirm\": true} to clear all history.",
                       "எல்லாவற்றையும் அழிக்க உறுதி செய்யவும்.")
    return {"deleted": HistoryStore(db).clear(profile.id)}


def _parent_family(request: Request, db: sqlite3.Connection) -> Optional[int]:
    token = request.cookies.get(security.PARENT_COOKIE)
    if not token:
        return None
    row = db.execute("SELECT family_id FROM parent_sessions WHERE token_hash = ?",
                     (auth_store.token_hash(token),)).fetchone()
    return int(row["family_id"]) if row else None


@router.get("/api/family/history")
def family_history(request: Request, profile_id: int, limit: int = Query(20, ge=1, le=100),
                   _parent: None = Depends(require_parent),
                   db: sqlite3.Connection = Depends(get_db)) -> dict:
    """One child's sessions (summaries only, no turn text) for the parent view."""
    child = auth_store.get_profile(db, profile_id)
    if child is None or child.family_id != _parent_family(request, db):
        raise ApiError(404, "not_found", "No such child.", "இந்தக் குழந்தை இல்லை.")
    sessions = HistoryStore(db).sessions(profile_id, limit=limit)
    return {"profile": {"id": child.id, "display_name": child.display_name},
            "sessions": [{k: s[k] for k in ("id", "kind", "topic_id", "started_at",
                                            "ended_at", "summary", "followups")} for s in sessions]}
