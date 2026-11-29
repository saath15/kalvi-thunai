"""Routes for the To-dos, Study Coach and Notes pages and the parent's controls
(docs/api-pages.md). Signed-in student, own rows only; the family settings need the parent PIN."""

from __future__ import annotations

import sqlite3
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict, Field

from ..auth import security
from ..auth import store as auth_store
from ..auth.context import get_current_profile, get_db, require_parent
from ..auth.errors import ApiError
from ..auth.store import Profile
from ..reports.catalog import get_catalog
from . import store as S

router = APIRouter(dependencies=[Depends(security.check_origin)])


def _err(exc: S.PagesError) -> ApiError:
    if exc.code == "not_found":
        return ApiError(404, "not_found", str(exc), "இது இல்லை.")
    return ApiError(422, "invalid", str(exc), "சில விவரங்கள் சரியாக இல்லை.")


class TodoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["homework", "revision", "exam", "own"]
    title: str = Field(min_length=1, max_length=120)
    topic_id: Optional[str] = Field(default=None, max_length=60)
    due: Optional[str] = None
    time: Optional[str] = None
    subject: Optional[str] = Field(default=None, max_length=10)


class TodoPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Optional[str] = Field(default=None, min_length=1, max_length=120)
    due: Optional[str] = None
    time: Optional[str] = None
    done: Optional[bool] = None
    subject: Optional[str] = Field(default=None, max_length=10)


class NotePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Optional[str] = Field(default=None, min_length=1, max_length=120)
    text: Optional[str] = Field(default=None, max_length=2000)


class NoteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=120)
    card: Optional[dict[str, Any]] = None
    text: Optional[str] = Field(default=None, max_length=2000)
    topic_id: Optional[str] = Field(default=None, max_length=60)
    page: Optional[int] = Field(default=None, ge=1, le=2000)
    source: Literal["doubt", "lesson", "own"] = "own"
    history_session_id: Optional[int] = None


class ConfirmIn(BaseModel):
    confirm: bool = False


class FamilySettingsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    daily_minutes: Optional[int] = Field(default=None, ge=15, le=240)
    weekly_report: Optional[bool] = None


# ---- to-dos ---------------------------------------------------------------------------------

@router.get("/api/todos")
def todos(request: Request, from_: Optional[str] = Query(None, alias="from"),
          days: int = Query(7, ge=1, le=62), profile: Profile = Depends(get_current_profile),
          db: sqlite3.Connection = Depends(get_db)) -> dict:
    try:
        return S.list_todos(db, profile.id, get_catalog(request.app.state.settings.data_dir),
                            start=from_, days=days)
    except S.PagesError as exc:
        raise _err(exc) from None


@router.post("/api/todos", status_code=201)
def add_todo(body: TodoIn, profile: Profile = Depends(get_current_profile),
             db: sqlite3.Connection = Depends(get_db)) -> dict:
    try:
        return S.add_todo(db, profile.id, kind=body.kind, title=body.title, topic_id=body.topic_id,
                          due=body.due, time_=body.time, subject=body.subject)
    except S.PagesError as exc:
        raise _err(exc) from None


@router.patch("/api/todos/{todo_id}")
def patch_todo(todo_id: int, body: TodoPatch, profile: Profile = Depends(get_current_profile),
               db: sqlite3.Connection = Depends(get_db)) -> dict:
    changes = body.model_dump(exclude_unset=True)
    try:
        return S.update_todo(db, profile.id, todo_id, changes)
    except S.PagesError as exc:
        raise _err(exc) from None


@router.delete("/api/todos/{todo_id}")
def delete_todo(todo_id: int, profile: Profile = Depends(get_current_profile),
                db: sqlite3.Connection = Depends(get_db)) -> dict:
    try:
        return {"deleted": S.delete_todo(db, profile.id, todo_id)}
    except S.PagesError as exc:
        raise _err(exc) from None


# ---- coach ----------------------------------------------------------------------------------

@router.get("/api/coach")
def coach(request: Request, profile: Profile = Depends(get_current_profile),
          db: sqlite3.Connection = Depends(get_db)) -> dict:
    return S.coach(db, profile, get_catalog(request.app.state.settings.data_dir))


# ---- notes ----------------------------------------------------------------------------------

@router.get("/api/notes")
def notes(q: Optional[str] = Query(None, max_length=100), limit: int = Query(50, ge=1, le=200),
          offset: int = Query(0, ge=0, le=100000), profile: Profile = Depends(get_current_profile),
          db: sqlite3.Connection = Depends(get_db)) -> dict:
    return {"notes": S.list_notes(db, profile.id, q, limit, offset)}


@router.post("/api/notes", status_code=201)
def add_note(body: NoteIn, profile: Profile = Depends(get_current_profile),
             db: sqlite3.Connection = Depends(get_db)) -> dict:
    try:
        return S.add_note(db, profile.id, title=body.title, source=body.source, card=body.card,
                          text=body.text, topic_id=body.topic_id, page=body.page,
                          history_session_id=body.history_session_id)
    except S.PagesError as exc:
        raise _err(exc) from None


@router.patch("/api/notes/{note_id}")
def patch_note(note_id: int, body: NotePatch, profile: Profile = Depends(get_current_profile),
               db: sqlite3.Connection = Depends(get_db)) -> dict:
    try:
        return S.update_note(db, profile.id, note_id, body.model_dump(exclude_unset=True))
    except S.PagesError as exc:
        raise _err(exc) from None


@router.delete("/api/notes/{note_id}")
def delete_note(note_id: int, profile: Profile = Depends(get_current_profile),
                db: sqlite3.Connection = Depends(get_db)) -> dict:
    try:
        return {"deleted": S.delete_note(db, profile.id, note_id)}
    except S.PagesError as exc:
        raise _err(exc) from None


@router.delete("/api/notes")
def clear_notes(body: ConfirmIn, profile: Profile = Depends(get_current_profile),
                db: sqlite3.Connection = Depends(get_db)) -> dict:
    if not body.confirm:
        raise ApiError(422, "confirm_required", 'Send {"confirm": true} to delete all notes.',
                       "எல்லாக் குறிப்புகளையும் அழிக்க உறுதி செய்யவும்.")
    return {"deleted": S.clear_notes(db, profile.id)}


# ---- parent controls ------------------------------------------------------------------------

def _parent_family(request: Request, db: sqlite3.Connection) -> int:
    token = request.cookies.get(security.PARENT_COOKIE, "")
    row = db.execute("SELECT family_id FROM parent_sessions WHERE token_hash = ?",
                     (auth_store.token_hash(token),)).fetchone()
    if row is None:
        raise ApiError(403, "parent_pin_required", "A parent needs to enter the parent PIN.",
                       "பெற்றோர் PIN தேவை.")
    return int(row["family_id"])


@router.get("/api/family/settings")
def get_family_settings(request: Request, _p: None = Depends(require_parent),
                        db: sqlite3.Connection = Depends(get_db)) -> dict:
    return S.family_settings(db, _parent_family(request, db))


@router.patch("/api/family/settings")
def patch_family_settings(request: Request, body: FamilySettingsIn,
                          _p: None = Depends(require_parent),
                          db: sqlite3.Connection = Depends(get_db)) -> dict:
    return S.set_family_settings(db, _parent_family(request, db), body.model_dump(exclude_unset=True))
