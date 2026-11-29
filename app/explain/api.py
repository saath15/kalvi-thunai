"""HTTP routes for the explanation ladder (see docs/api-explain.md).

POST /api/explain          {"question", "level"?, "stream"?}  start a doubt (a new ladder)
POST /api/explain/simpler  {"stream"?}                         one level down ("Simpler please")
POST /api/explain/check    {"answer"}                          score the check question answer
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from collections import OrderedDict
from typing import Any, Callable, Iterator, Optional

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ..auth import security
from ..auth.context import get_current_profile, get_db
from ..auth.errors import ApiError
from ..auth.store import Profile
from ..progress.store import ProgressStore

router = APIRouter(dependencies=[Depends(security.check_origin)])

_TTL = 30 * 60
_MAX = 500
_lock = threading.Lock()
_ladders: "OrderedDict[int, tuple[float, Any]]" = OrderedDict()


class ExerciseRef(BaseModel):
    """A doubt about one book exercise: the explanation is built from that exercise's own row."""
    unit_no: int = Field(ge=1, le=40)
    part_no: int = Field(ge=1, le=20)
    q_no: int = Field(ge=1, le=99)


class ExplainIn(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    level: Optional[int] = Field(default=None, ge=1, le=4)
    stream: bool = False
    exercise: Optional[ExerciseRef] = None


class SimplerIn(BaseModel):
    stream: bool = False


class CheckIn(BaseModel):
    answer: str = Field(min_length=1, max_length=1000)


def _profile_dict(p: Profile) -> dict:
    return {"id": p.id, "display_name": p.display_name, "class": p.klass, "medium": p.medium,
            "talk_language": p.talk_language}


def get_ladder_factory(request: Request) -> Callable[[dict], Any]:
    """FastAPI dependency; tests swap in fakes with app.dependency_overrides."""
    from .ladder import Ladder
    from .retrieval import BookRetriever
    data_dir = request.app.state.settings.data_dir
    return lambda profile: Ladder(profile, retriever=BookRetriever(data_dir))


def _get(pid: int) -> Optional[Any]:
    with _lock:
        hit = _ladders.get(pid)
        if not hit or time.time() - hit[0] > _TTL:
            _ladders.pop(pid, None)
            return None
        _ladders.move_to_end(pid)
        return hit[1]


def _put(pid: int, ladder: Any) -> None:
    with _lock:
        _ladders[pid] = (time.time(), ladder)
        _ladders.move_to_end(pid)
        while len(_ladders) > _MAX:
            _ladders.popitem(last=False)


def reset_ladders() -> None:
    with _lock:
        _ladders.clear()


def _dump(ev: dict) -> dict:
    if ev.get("type") == "final":
        return {"type": "final", "explanation": ev["explanation"].model_dump()}
    return ev


def _respond(events: Iterator[dict], stream: bool):
    if stream:
        def sse():
            for ev in events:
                yield f"event: {ev['type']}\ndata: {json.dumps(_dump(ev), ensure_ascii=False)}\n\n"
        return StreamingResponse(sse(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-store"})
    final = None
    for ev in events:
        if ev["type"] == "final":
            final = ev["explanation"]
    return final.model_dump() if final is not None else {}


def _best_level(db: sqlite3.Connection, pid: int) -> int:
    store = ProgressStore(db)
    fn = getattr(store, "best_level", None)
    try:
        return int(fn(pid) or 1) if fn else 1
    except Exception:  # noqa: BLE001
        return 1


def _recorded(events: Iterator[dict], request: Request, profile_id: int, question: str,
              kind: str = "doubt") -> Iterator[dict]:
    """Pass events through; at the end store the doubt in the student's history."""
    for ev in events:
        yield ev
        if ev.get("type") == "final":
            _remember(request, profile_id, question, ev["explanation"], kind)


def _remember(request: Request, profile_id: int, question: str, exp: Any, kind: str) -> None:
    from .. import db as dbmod
    from ..history.store import HistoryStore
    try:
        conn = dbmod.connect(request.app.state.settings.db_file)
        try:
            store = HistoryStore(conn)
            card = getattr(exp, "card", None)
            sid = store.start_session(profile_id, kind, title=getattr(card, "title", None) or question,
                                      topic_id=(exp.citations[0].topic_id if exp.citations else None))
            store.add_turn(sid, "student", question)
            meta = {"card": card.model_dump() if card is not None else None,
                    "book": [{"topic_id": c.topic_id, "page": c.page, "chunk_id": c.chunk_id}
                             for c in exp.citations if not c.url]}
            store.add_turn(sid, "thunai", " ".join(exp.sentences), meta=meta)
            store.end_session(sid, summarize=lambda turns: {"summary": question[:120]})
        finally:
            conn.close()
    except Exception:  # noqa: BLE001 - history must never break an answer
        pass


@router.post("/api/explain")
def explain(body: ExplainIn, request: Request, profile: Profile = Depends(get_current_profile),
            db: sqlite3.Connection = Depends(get_db),
            factory: Callable[[dict], Any] = Depends(get_ladder_factory)):
    ladder = factory(_profile_dict(profile))
    ladder.progress = ProgressStore(db)
    level = body.level or _best_level(db, profile.id)
    question = body.question
    if body.exercise is not None:
        question = _exercise_doubt(request, profile, ladder, body)
    _put(profile.id, ladder)
    events = _recorded(ladder.stream_start(question, level=level), request, profile.id, question)
    return _respond(events, body.stream)


def _exercise_doubt(request: Request, profile: Profile, ladder: Any, body: ExplainIn) -> str:
    """Ground the ladder in the exercise's own row and book text; returns the question to explain:
    the exercise itself, plus the student's own doubt when they typed one."""
    from pathlib import Path
    from ..practice import check as ex_check
    from ..security.sanitize import clean_text

    data_dir = Path(request.app.state.settings.data_dir)
    ref = body.exercise
    try:
        q, sources = ex_check.explain_sources(data_dir, data_dir / "exercises", profile,
                                              ref.unit_no, ref.part_no, ref.q_no)
    except ex_check.NotFound:
        raise ApiError(404, "no_exercise", "That question was not found.") from None
    ladder.retriever = ex_check.ExerciseRetriever(ladder.retriever, sources)
    text = ex_check.explain_text(q)
    asked = clean_text(body.question, 300)
    norm = lambda t: " ".join(t.lower().split())  # noqa: E731
    if asked and norm(asked) not in (norm(text), norm(q.text)):
        text = f"{text} The student's doubt: {asked}"[:500]
    return text


@router.post("/api/explain/simpler")
def simpler(body: Optional[SimplerIn] = None, profile: Profile = Depends(get_current_profile),
            db: sqlite3.Connection = Depends(get_db)):
    ladder = _get(profile.id)
    if ladder is None or not getattr(ladder, "level", 0):
        raise ApiError(409, "no_explanation", "Ask a doubt first.", "முதலில் ஒரு சந்தேகம் கேளுங்கள்.")
    ladder.progress = ProgressStore(db)
    return _respond(ladder.stream_simpler(), bool(body and body.stream))


@router.post("/api/explain/check")
def check(body: CheckIn, profile: Profile = Depends(get_current_profile),
          db: sqlite3.Connection = Depends(get_db)) -> dict:
    ladder = _get(profile.id)
    if ladder is None or not getattr(ladder, "level", 0):
        raise ApiError(409, "no_explanation", "Ask a doubt first.", "முதலில் ஒரு சந்தேகம் கேளுங்கள்.")
    ladder.progress = ProgressStore(db)
    res = ladder.check_answer(body.answer)
    return res.model_dump()
