"""POST /api/voice/command: the voice command router over HTTP (no WebSocket needed).

The server fills the profile from the signed-in session (the client cannot claim another
student), the family's profile names for switch_profile, and the topic titles for the
student's class from data/topics.json when the client sends none.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Callable, Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from ..auth import security
from ..auth.context import get_current_profile, get_db
from ..auth.store import Profile
from . import router as voice_router

router = APIRouter(dependencies=[Depends(security.check_origin)])  # same CSRF rule as auth


class CommandIn(BaseModel):
    transcript: str = Field(max_length=1000)
    context: Optional[dict[str, Any]] = None


def get_router_complete() -> Optional[Callable[[list[dict]], str]]:
    """FastAPI dependency; tests swap in a fake LLM with app.dependency_overrides."""
    return None


def _class_topics(data_dir: Path, klass: int) -> list[dict]:
    path = Path(data_dir) / "topics.json"
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    topics = raw.get("topics", []) if isinstance(raw, dict) else raw
    return [{"id": t.get("id"), "title_en": t.get("title_en"), "title_ta": t.get("title_ta")}
            for t in topics if isinstance(t, dict) and t.get("class") in (klass, None)]


def build_context(profile: Profile, client_ctx: Optional[dict], db: sqlite3.Connection,
                  data_dir: Path) -> dict:
    ctx = dict(client_ctx or {})
    ctx["profile"] = {"name": profile.display_name, "class": profile.klass,
                      "medium": profile.medium, "talk_language": profile.talk_language}
    if not ctx.get("topics"):
        ctx["topics"] = _class_topics(data_dir, profile.klass)
    rows = db.execute("SELECT display_name FROM profiles WHERE family_id = ? AND id != ?"
                      " ORDER BY id", (profile.family_id, profile.id)).fetchall()
    ctx["profile_names"] = [r["display_name"] for r in rows]
    return ctx


@router.post("/api/voice/command")
def voice_command(body: CommandIn, request: Request,
                  profile: Profile = Depends(get_current_profile),
                  db: sqlite3.Connection = Depends(get_db),
                  complete=Depends(get_router_complete)) -> dict:
    ctx = build_context(profile, body.context, db, request.app.state.settings.data_dir)
    return voice_router.route(body.transcript, ctx, complete=complete).model_dump()
