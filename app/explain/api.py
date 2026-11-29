"""HTTP routes for the explanation ladder (see docs/api-explain.md).

POST /api/explain          {"question", "level"?, "stream"?}  start a doubt (a new ladder)
POST /api/explain/simpler  {"stream"?}                         one level down ("Simpler please")
POST /api/explain/check    {"answer"}                          score the check question answer
"""

from __future__ import annotations

import json
import logging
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

log = logging.getLogger("kt.explain")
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


def _calm(events: Iterator[dict], ladder: Any) -> Iterator[dict]:
    """Whatever goes wrong inside the ladder (a provider timeout, a failed lookup) ends as one calm
    card, never an HTTP 500 and never the provider's words. The cause is logged."""
    try:
        yield from events
    except Exception as exc:  # noqa: BLE001
        log.warning("explain failed: %s: %s", type(exc).__name__, str(exc)[:200])
        from .ladder import LINES
        from .types import AnswerCard, Explanation
        talk = getattr(ladder, "talk", "tamil")
        text = (LINES["try_again"].get(talk) or LINES["try_again"]["tamil"])
        card = AnswerCard(title=(getattr(ladder, "question", "") or "")[:60] or "-", short_answer=text,
                          level=1, language=talk, from_model=False)
        yield {"type": "final", "explanation": Explanation(question=getattr(ladder, "question", "") or "",
                                                          sentences=[text], card=card, unavailable=True)}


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


_EXTRACT = (
    "A school student typed a doubt. If it names a textbook exercise or question by number (for example "
    "'exercise 1.2, 3rd sum', 'unit 2 question 5', 'page 40 q 3'), reply JSON only: "
    '{"lookup": true, "subject": "maths|science|social|english|tamil", "exercise": "<set label like 2.3 or null>", '
    '"unit": <number or null>, "part": <number or null>, "q": <question number>, "page": <number or null>}. '
    'Otherwise reply {"lookup": false}. Never answer the question itself.')


def _typed_exercise(request: Request, profile: Profile, question: str) -> Optional[str]:
    """A doubt that names a book exercise by number ("exercise 1.2, 3rd sum"): the same lookup the
    voice tool and the Exercises page use, then the exercise itself is what gets explained. None when
    the doubt does not name one, or the numbers do not match a single question."""
    if not any(ch.isdigit() for ch in question) or len(question) > 200:
        return None
    try:
        from ..book import llm
        from ..book.exercises import find_exercise
        from ..security.policy import build_messages

        raw = llm.complete(build_messages(_EXTRACT, {"STUDENT DOUBT": question}, "Reply now."),
                           json_mode=True, max_tokens=120, temperature=0.0, timeout=12.0).text
        ref = llm.parse_json(raw)
        if not isinstance(ref, dict) or not ref.get("lookup") or not ref.get("q"):
            return None

        def num(v: Any) -> Optional[int]:
            try:
                return int(v) if v is not None else None
            except (TypeError, ValueError):
                return None

        subject = ref.get("subject") if ref.get("subject") in ("maths", "science", "social", "english", "tamil") \
            else "maths" if ref.get("exercise") else "science"
        got = find_exercise(request.app.state.settings, int(profile.klass), "ta" if profile.medium == "tamil" else "en",
                            unit_no=num(ref.get("unit")), part=num(ref.get("part")), q_no=num(ref.get("q")),
                            page=num(ref.get("page")), subject=subject,
                            exercise=str(ref["exercise"]) if ref.get("exercise") else None)
    except Exception as exc:  # noqa: BLE001 - a failed lookup means the doubt is simply answered as typed
        log.warning("typed exercise lookup failed: %s: %s", type(exc).__name__, str(exc)[:150])
        return None
    if not got.get("found"):
        return None
    m = got["match"]
    opts = " ".join(f"({chr(97 + i)}) {o}" for i, o in enumerate((m.get("options") or [])[:4]))
    label = f"Exercise {m['exercise']}, " if m.get("exercise") else ""
    return (f"Explain step by step how to work out this textbook question ({label}question {m['q_no']}, page "
            f"{m.get('page')}): {m['question']} {opts}")[:500]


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
    else:
        question = _typed_exercise(request, profile, question) or question
    _put(profile.id, ladder)
    events = _recorded(_calm(ladder.stream_start(question, level=level), ladder), request, profile.id, question)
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
    return _respond(_calm(ladder.stream_simpler(), ladder), bool(body and body.stream))


@router.post("/api/explain/check")
def check(body: CheckIn, profile: Profile = Depends(get_current_profile),
          db: sqlite3.Connection = Depends(get_db)) -> dict:
    ladder = _get(profile.id)
    if ladder is None or not getattr(ladder, "level", 0):
        raise ApiError(409, "no_explanation", "Ask a doubt first.", "முதலில் ஒரு சந்தேகம் கேளுங்கள்.")
    ladder.progress = ProgressStore(db)
    res = ladder.check_answer(body.answer)
    return res.model_dump()
