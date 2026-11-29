"""Practice routes (signed-in student, own class and lower). Shapes: docs/api-practice.md.

GET  /api/exercises?class=&medium=&subject=&unit=&part=&exercise=&q=&page=   book exercises as printed
     (exercise=2.3 with q=5 is the maths "Exercise 2.3, sum 5"; subject defaults to science)
POST /api/exercises/check {unit_no, part_no, q_no, answer, try_no, asked_help}  a friend checks it
GET  /api/quiz?count=5                                    "Quiz me" from pack content, no LLM
POST /api/quiz/answer {question_id, choice}               score it and record progress
"""

from __future__ import annotations

import random
import sqlite3
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from ..auth import security as auth_security
from ..auth.context import get_db
from ..auth.errors import ApiError
from ..auth.store import Profile
from ..book import exercises as ex
from ..book.api import allowed_class
from ..book.store import BookStore
from ..progress import ProgressStore
from ..security.limits import ai_guard, profile_limit
from . import check as exercise_check
from .quiz import BadQuestion, QuizBuilder, record_answer, targets_for

router = APIRouter(dependencies=[Depends(auth_security.check_origin)])
_stores: dict[str, BookStore] = {}
_MEDIUM = {"english": "en", "tamil": "ta"}


def _data_dir(request: Request) -> Path:
    return Path(request.app.state.settings.data_dir)


def _store(request: Request) -> BookStore:
    d = str(_data_dir(request))
    if d not in _stores:
        _stores[d] = BookStore(Path(d))
    return _stores[d]


def _exercise_dir(request: Request) -> Path:
    return _data_dir(request) / "exercises"  # built locally (scripts/extract_exercises.py)


@router.get("/api/exercises")
def exercises(request: Request, klass: Optional[int] = Query(None, alias="class", ge=6, le=10),
              medium: Optional[str] = Query(None, pattern="^(en|ta)$"),
              unit: Optional[int] = Query(None, ge=1, le=40),
              part: Optional[str] = Query(None, max_length=40),
              q: Optional[int] = Query(None, ge=1, le=99),
              page: Optional[int] = Query(None, ge=1, le=999),
              subject: str = Query("science", pattern="^(science|maths|social|english|tamil)$"),
              exercise: Optional[str] = Query(None, max_length=20, pattern=r"^[A-Za-z ]{0,10}\d{1,2}\s*[.\-]\s*\d{1,2}$"),
              profile: Profile = Depends(profile_limit("exercises", 60)),
              db: sqlite3.Connection = Depends(get_db)) -> dict:
    wanted = allowed_class(profile, klass)
    med = medium or _MEDIUM.get(profile.medium, "en")
    folder = _exercise_dir(request)
    if not folder.exists():
        return {"available": False, "reason": "the book exercises are not built on this server"}
    books = ex.load_books(wanted, med, folder, subject)
    if not books:
        return {"available": False, "reason": f"no exercises for class {wanted} ({med})"}
    base = {"available": True, "class": wanted, "medium": med, "subject": subject}
    part_key = int(part) if part is not None and part.strip().isdigit() else part
    if exercise is not None or q is not None or page is not None:
        settings = type("S", (), {"data_dir": folder.parent})()
        return {"available": True, "subject": subject,
                **ex.find_exercise(settings, wanted, med, unit, part_key, q, page, subject=subject,
                                   exercise=exercise)}
    if unit is None:
        return {**base, "units": ex.list_units(books),
                "practised_today": exercise_check.practised_today(db, _data_dir(request), profile.id)}
    if part is None:
        parts = ex.unit_parts(books, unit)
        if parts is None:
            raise ApiError(404, "no_exercise", "That lesson has no exercises.")
        return {**base, "unit_no": unit, "parts": parts}
    found = ex.part_questions(books, unit, part_key)
    if found is None:
        raise ApiError(404, "no_exercise", "That part was not found.")
    return {**base, "unit_no": unit, **found}


@router.post("/api/exercises/check")
def exercise_answer(request: Request, body: exercise_check.CheckBody,
                    profile: Profile = Depends(ai_guard("exercise_check", 20)),
                    db: sqlite3.Connection = Depends(get_db)) -> dict:
    """Check one answer like a friend: verdict only from the book's own text (check.py)."""
    folder = _exercise_dir(request)
    if not folder.exists():
        raise ApiError(404, "no_exercise", "The book exercises are not built on this server.")
    try:
        return exercise_check.check(body, profile, _data_dir(request), folder, ProgressStore(db))
    except exercise_check.NotFound:
        raise ApiError(404, "no_exercise", "That question was not found.") from None


@router.get("/api/quiz")
def quiz(request: Request, count: int = Query(5, ge=1, le=10),
         profile: Profile = Depends(profile_limit("quiz", 30)),
         db: sqlite3.Connection = Depends(get_db)) -> dict:
    store = _store(request)
    targets, source = targets_for(store, ProgressStore(db), profile)
    questions = QuizBuilder(store).make(targets, count, random.randrange(1_000_000))
    return {"count": len(questions), "source": source, "questions": [x.public() for x in questions]}


class AnswerIn(BaseModel):
    question_id: str = Field(min_length=3, max_length=200)
    choice: str = Field(min_length=1, max_length=2)


@router.post("/api/quiz/answer")
def quiz_answer(request: Request, body: AnswerIn, profile: Profile = Depends(profile_limit("quiz_answer", 60)),
                db: sqlite3.Connection = Depends(get_db)) -> dict:
    store = _store(request)
    try:
        qn = QuizBuilder(store).from_id(body.question_id)
    except BadQuestion:
        raise ApiError(400, "bad_question", "That question is not valid.") from None
    allowed_class(profile, qn.topic.get("class"))
    if body.choice not in {o["id"] for o in qn.options}:
        raise ApiError(400, "bad_choice", "That choice is not one of the options.")
    correct = body.choice == qn.correct
    saved = record_answer(ProgressStore(db), profile.id, qn, correct)
    return {"correct": correct, "correct_option": qn.correct, "idea_id": qn.idea_id,
            "topic_id": qn.topic["id"], "explanation_en": qn.explanation_en,
            "explanation_ta": qn.explanation_ta, "page": qn.page, "mastery": saved["mastery"],
            "revisit_scheduled": saved["revisit_scheduled"]}
