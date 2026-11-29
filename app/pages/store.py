"""To-dos, Study Coach and Notes (docs/api-pages.md). Plain functions over one sqlite3 connection,
so talk mode can offer them as voice tools (add_todo, tick_todo, list_todos) and the HTTP routes in
app/pages/api.py stay thin. Every function takes the signed-in profile id and only touches that
student's rows. Text is stored redacted with strip_pii.
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional

from ..progress.store import NEEDS_WORK, ProgressStore
from ..reports.catalog import Catalog
from ..security.sanitize import clean_text, strip_pii

IST = timezone(timedelta(seconds=19800))
SUBJECTS = ("science", "maths", "social", "english", "tamil")
TODO_KINDS = ("homework", "revision", "exam", "own")
NOTE_SOURCES = ("doubt", "lesson", "own")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
PER_DAY = 3
ITEM_MINUTES = 10


class PagesError(ValueError):
    """Bad input (the routes turn it into 422) or a missing row (404)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _now(now: Optional[float]) -> float:
    return time.time() if now is None else float(now)


def today(now: Optional[float] = None) -> date:
    return datetime.fromtimestamp(_now(now), IST).date()


def _day(ts: float) -> date:
    return datetime.fromtimestamp(ts, IST).date()


def _text(value: Any, limit: int) -> str:
    return strip_pii(clean_text(str(value or ""), max_len=limit))


def _check_date(value: Optional[str], field: str) -> Optional[str]:
    if value is None or value == "":
        return None
    if not _DATE.match(str(value)):
        raise PagesError("invalid", f"{field} must be YYYY-MM-DD")
    try:
        date.fromisoformat(str(value))
    except ValueError as exc:
        raise PagesError("invalid", f"{field} is not a real date") from exc
    return str(value)


def _check_subject(value: Optional[str]) -> str:
    subject = str(value or "").strip().lower()
    if subject and subject not in SUBJECTS:
        raise PagesError("invalid", "subject must be science, maths, social, english or tamil")
    return subject


def _check_time(value: Optional[str]) -> Optional[str]:
    if value is None or value == "":
        return None
    if not _TIME.match(str(value)):
        raise PagesError("invalid", "time must be HH:MM")
    return str(value)


# ---- to-dos ---------------------------------------------------------------------------------

def _todo(r: sqlite3.Row) -> dict:
    return {"id": r["id"], "kind": r["kind"], "title": r["title"], "topic_id": r["topic_id"],
            "subject": r["subject"],
            "due": r["due"], "time": r["time"], "done": bool(r["done"]), "done_at": r["done_at"],
            "source": r["source"], "revisit_id": None, "created_at": r["created_at"]}


def get_todo(conn: sqlite3.Connection, profile_id: int, todo_id: int) -> dict:
    r = conn.execute("SELECT * FROM todos WHERE id = ? AND profile_id = ?", (todo_id, profile_id)).fetchone()
    if r is None:
        raise PagesError("not_found", "No such to-do.")
    return _todo(r)


def add_todo(conn: sqlite3.Connection, profile_id: int, *, kind: str, title: str,
             topic_id: Optional[str] = None, due: Optional[str] = None, time_: Optional[str] = None,
             source: str = "student", now: Optional[float] = None, subject: Optional[str] = None) -> dict:
    if kind not in TODO_KINDS:
        raise PagesError("invalid", "kind must be homework, revision, exam or own")
    title = _text(title, 120)
    if not title:
        raise PagesError("invalid", "title is required")
    due = _check_date(due, "due")
    if kind == "exam" and not due:
        raise PagesError("invalid", "an exam needs a due date")
    cur = conn.execute(
        "INSERT INTO todos (profile_id, kind, title, topic_id, due, time, source, created_at, subject)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (profile_id, kind, title, (topic_id or None) and _text(topic_id, 60), due,
         _check_time(time_), source, _now(now), _check_subject(subject)))
    conn.commit()
    return get_todo(conn, profile_id, int(cur.lastrowid))


def tick_todo(conn: sqlite3.Connection, profile_id: int, todo_id: int, done: bool = True,
              now: Optional[float] = None) -> dict:
    """Mark a to-do done (or not). A negative id is a due revisit: done completes the revisit."""
    if todo_id < 0:
        row = conn.execute("SELECT id FROM revisits WHERE id = ? AND profile_id = ?",
                           (-todo_id, profile_id)).fetchone()
        if row is None:
            raise PagesError("not_found", "No such to-do.")
        if not done:
            raise PagesError("invalid", "a revision from the schedule can only be marked done")
        ProgressStore(conn).complete_revisit(-todo_id, now=now)
        return {"id": todo_id, "done": True, "revisit_id": -todo_id}
    get_todo(conn, profile_id, todo_id)
    conn.execute("UPDATE todos SET done = ?, done_at = ? WHERE id = ? AND profile_id = ?",
                 (1 if done else 0, _now(now) if done else None, todo_id, profile_id))
    conn.commit()
    return get_todo(conn, profile_id, todo_id)


def update_todo(conn: sqlite3.Connection, profile_id: int, todo_id: int, changes: dict,
                now: Optional[float] = None) -> dict:
    if todo_id < 0:
        if set(changes) - {"done"}:
            raise PagesError("invalid", "a revision from the schedule can only be marked done")
        return tick_todo(conn, profile_id, todo_id, bool(changes.get("done")), now=now)
    cur = get_todo(conn, profile_id, todo_id)
    if "title" in changes:
        title = _text(changes["title"], 120)
        if not title:
            raise PagesError("invalid", "title is required")
        conn.execute("UPDATE todos SET title = ? WHERE id = ? AND profile_id = ?", (title, todo_id, profile_id))
    if "subject" in changes:
        conn.execute("UPDATE todos SET subject = ? WHERE id = ? AND profile_id = ?",
                     (_check_subject(changes["subject"]), todo_id, profile_id))
    if "due" in changes:
        due = _check_date(changes["due"], "due")
        if cur["kind"] == "exam" and not due:
            raise PagesError("invalid", "an exam needs a due date")
        conn.execute("UPDATE todos SET due = ? WHERE id = ? AND profile_id = ?", (due, todo_id, profile_id))
    if "time" in changes:
        conn.execute("UPDATE todos SET time = ? WHERE id = ? AND profile_id = ?",
                     (_check_time(changes["time"]), todo_id, profile_id))
    conn.commit()
    if "done" in changes:
        return tick_todo(conn, profile_id, todo_id, bool(changes["done"]), now=now)
    return get_todo(conn, profile_id, todo_id)


def delete_todo(conn: sqlite3.Connection, profile_id: int, todo_id: int) -> int:
    if conn.execute("DELETE FROM todos WHERE id = ? AND profile_id = ?",
                    (todo_id, profile_id)).rowcount == 0:
        raise PagesError("not_found", "No such to-do.")
    conn.commit()
    return todo_id


def checkins(conn: sqlite3.Connection, profile_id: int, start: date, days: int) -> list[dict]:
    """One row per day in the window that had real study (no row means no study)."""
    lo = datetime(start.year, start.month, start.day, tzinfo=IST).timestamp()
    hi = lo + days * 86400.0
    by_day: dict[str, dict] = {}
    for r in conn.execute("SELECT started_at, seconds FROM lesson_sessions WHERE profile_id = ?"
                          " AND started_at >= ? AND started_at < ?", (profile_id, lo, hi)):
        d = by_day.setdefault(_day(r["started_at"]).isoformat(), {"seconds": 0.0, "sessions": 0, "covered": 0})
        d["seconds"] += float(r["seconds"] or 0)
        d["sessions"] += 1
    for r in conn.execute("SELECT ts FROM idea_results WHERE profile_id = ? AND status = 'covered'"
                          " AND ts >= ? AND ts < ?", (profile_id, lo, hi)):
        d = by_day.setdefault(_day(r["ts"]).isoformat(), {"seconds": 0.0, "sessions": 0, "covered": 0})
        d["covered"] += 1
    return [{"date": k, "minutes": round(v["seconds"] / 60.0), "sessions": v["sessions"],
             "ideas_covered": v["covered"]} for k, v in sorted(by_day.items())]


def list_todos(conn: sqlite3.Connection, profile_id: int, cat: Optional[Catalog] = None, *,
               start: Optional[str] = None, days: int = 7, now: Optional[float] = None) -> dict:
    t0 = date.fromisoformat(_check_date(start, "from")) if start else today(now)
    days = max(1, min(int(days), 62))
    end = t0 + timedelta(days=days)
    rows = conn.execute(
        "SELECT * FROM todos WHERE profile_id = ? AND ((due >= ? AND due < ?) OR (due IS NULL AND done = 0))"
        " ORDER BY due IS NULL, due, time IS NULL, time, id",
        (profile_id, t0.isoformat(), end.isoformat())).fetchall()
    items = [_todo(r) for r in rows]
    hi = datetime(end.year, end.month, end.day, tzinfo=IST).timestamp()
    for r in conn.execute("SELECT id, topic_id, interval_days, due_at FROM revisits WHERE profile_id = ?"
                          " AND done_at IS NULL AND due_at < ? ORDER BY due_at", (profile_id, hi)):
        card = cat.topic_card(r["topic_id"]) if cat else {"title_en": r["topic_id"], "title_ta": None}
        due = max(_day(r["due_at"]), today(now))
        items.append({"id": -r["id"], "kind": "revision", "title": card["title_ta"] or card["title_en"],
                      "title_en": card["title_en"], "topic_id": r["topic_id"], "due": due.isoformat(),
                      "time": None, "done": False, "done_at": None, "source": "revisit",
                      "revisit_id": r["id"], "created_at": r["due_at"], "subject": ""})
    return {"today": today(now).isoformat(), "items": items, "checkins": checkins(conn, profile_id, t0, days)}


# ---- notes ----------------------------------------------------------------------------------

def _note(r: sqlite3.Row) -> dict:
    card = None
    if r["card"]:
        try:
            card = json.loads(r["card"])
        except ValueError:
            card = None
    return {"id": r["id"], "title": r["title"], "card": card, "text": r["text"],
            "topic_id": r["topic_id"], "page": r["page"], "source": r["source"],
            "history_session_id": r["history_session_id"], "created_at": r["created_at"]}


def add_note(conn: sqlite3.Connection, profile_id: int, *, title: str, source: str,
             card: Optional[dict] = None, text: Optional[str] = None, topic_id: Optional[str] = None,
             page: Optional[int] = None, history_session_id: Optional[int] = None,
             now: Optional[float] = None) -> dict:
    if source not in NOTE_SOURCES:
        raise PagesError("invalid", "source must be doubt, lesson or own")
    title = _text(title, 120)
    if not title:
        raise PagesError("invalid", "title is required")
    card_json = None
    if card is not None:
        from ..explain.types import AnswerCard
        try:
            card_json = strip_pii(AnswerCard.model_validate(card).model_dump_json())
        except Exception as exc:  # noqa: BLE001 - pydantic ValidationError
            raise PagesError("invalid", "card is not a valid answer card") from exc
    body = _text(text, 2000) if text else None
    if card_json is None and not body:
        raise PagesError("invalid", "a note needs a card or text")
    if history_session_id is not None:  # only the student's own history can be linked
        own = conn.execute("SELECT 1 FROM history_sessions WHERE id = ? AND profile_id = ?",
                           (history_session_id, profile_id)).fetchone()
        history_session_id = history_session_id if own else None
    cur = conn.execute(
        "INSERT INTO notes (profile_id, title, card, text, topic_id, page, source, history_session_id,"
        " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (profile_id, title, card_json, body, (topic_id or None) and _text(topic_id, 60),
         int(page) if page is not None else None, source, history_session_id, _now(now)))
    conn.commit()
    r = conn.execute("SELECT * FROM notes WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _note(r)


def list_notes(conn: sqlite3.Connection, profile_id: int, q: Optional[str] = None,
               limit: int = 50, offset: int = 0) -> list[dict]:
    if q:
        like = "%" + clean_text(q, 100).replace("\\", "").replace("%", "").replace("_", "") + "%"
        rows = conn.execute(
            "SELECT * FROM notes WHERE profile_id = ? AND (title LIKE ? OR text LIKE ? OR card LIKE ?)"
            " ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
            (profile_id, like, like, like, int(limit), int(offset)))
    else:
        rows = conn.execute("SELECT * FROM notes WHERE profile_id = ? ORDER BY created_at DESC, id DESC"
                            " LIMIT ? OFFSET ?", (profile_id, int(limit), int(offset)))
    return [_note(r) for r in rows]


def update_note(conn: sqlite3.Connection, profile_id: int, note_id: int, changes: dict) -> dict:
    """Change a note's title or the student's own words on it (a saved answer card stays as it was)."""
    r = conn.execute("SELECT * FROM notes WHERE id = ? AND profile_id = ?", (note_id, profile_id)).fetchone()
    if r is None:
        raise PagesError("not_found", "No such note.")
    title, body = r["title"], r["text"]
    if "title" in changes:
        title = _text(changes["title"], 120)
        if not title:
            raise PagesError("invalid", "title is required")
    if "text" in changes:
        body = _text(changes["text"], 2000) if changes["text"] else None
        if not body and not r["card"]:
            raise PagesError("invalid", "a note needs a card or text")
    conn.execute("UPDATE notes SET title = ?, text = ? WHERE id = ? AND profile_id = ?",
                 (title, body, note_id, profile_id))
    conn.commit()
    return _note(conn.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone())


def delete_note(conn: sqlite3.Connection, profile_id: int, note_id: int) -> int:
    if conn.execute("DELETE FROM notes WHERE id = ? AND profile_id = ?",
                    (note_id, profile_id)).rowcount == 0:
        raise PagesError("not_found", "No such note.")
    conn.commit()
    return note_id


def clear_notes(conn: sqlite3.Connection, profile_id: int) -> int:
    n = conn.execute("DELETE FROM notes WHERE profile_id = ?", (profile_id,)).rowcount
    conn.commit()
    return n


# ---- study coach ----------------------------------------------------------------------------

def family_settings(conn: sqlite3.Connection, family_id: int) -> dict:
    r = conn.execute("SELECT daily_minutes, weekly_report FROM family WHERE id = ?", (family_id,)).fetchone()
    if r is None:
        return {"daily_minutes": None, "weekly_report": True}
    return {"daily_minutes": r["daily_minutes"], "weekly_report": bool(r["weekly_report"])}


def set_family_settings(conn: sqlite3.Connection, family_id: int, changes: dict) -> dict:
    if "daily_minutes" in changes:
        dm = changes["daily_minutes"]
        if dm is not None and not 15 <= int(dm) <= 240:
            raise PagesError("invalid", "daily_minutes must be 15 to 240, or null")
        conn.execute("UPDATE family SET daily_minutes = ? WHERE id = ?",
                     (int(dm) if dm is not None else None, family_id))
    if "weekly_report" in changes:
        conn.execute("UPDATE family SET weekly_report = ? WHERE id = ?",
                     (1 if changes["weekly_report"] else 0, family_id))
    conn.commit()
    return family_settings(conn, family_id)


def coach(conn: sqlite3.Connection, profile: Any, cat: Catalog, now: Optional[float] = None) -> dict:
    """The next test and a 7-day plan from real data only (revisits, weak ideas, test topics,
    the next unseen topic in book order). At most 3 items a day."""
    pid = profile.id
    t = today(now)
    store = ProgressStore(conn)
    exam = conn.execute("SELECT * FROM todos WHERE profile_id = ? AND kind = 'exam' AND done = 0"
                        " AND due >= ? ORDER BY due, id LIMIT 1", (pid, t.isoformat())).fetchone()
    next_test = None
    if exam is not None:
        due = date.fromisoformat(exam["due"])
        next_test = {"todo_id": exam["id"], "title": exam["title"], "due": exam["due"],
                     "days_left": (due - t).days, "topics": [exam["topic_id"]] if exam["topic_id"] else []}
    days = [t + timedelta(days=i) for i in range(7)]
    plan: dict[date, list[dict]] = {d: [] for d in days}
    seen: set[tuple] = set()

    def item(kind: str, topic_id: str, reason: str, idea_id: Optional[str] = None) -> dict:
        card = cat.topic_card(topic_id)
        idea = cat.idea(topic_id, idea_id) if idea_id else None
        return {"kind": kind, "topic_id": topic_id, "title_en": card["title_en"], "title_ta": card["title_ta"],
                "idea_id": idea_id, "idea_en": idea["idea_en"] if idea else None,
                "page": (idea["page"] if idea else None) or card["page"], "minutes": ITEM_MINUTES,
                "reason": reason}

    def place(it: dict, earliest: date, latest: Optional[date] = None) -> bool:
        key = (it["topic_id"], it["idea_id"], it["kind"])
        if key in seen:
            return False
        for d in days:
            if d < earliest or (latest is not None and d > latest):
                continue
            if len(plan[d]) < PER_DAY:
                plan[d].append(it)
                seen.add(key)
                return True
        return False

    hi = datetime(days[-1].year, days[-1].month, days[-1].day, tzinfo=IST).timestamp() + 86400.0
    for r in conn.execute("SELECT topic_id, due_at FROM revisits WHERE profile_id = ? AND done_at IS NULL"
                          " AND due_at < ? ORDER BY due_at", (pid, hi)):
        place(item("revise", r["topic_id"], "revisit_due"), max(_day(r["due_at"]), t))
    if next_test:
        before = date.fromisoformat(next_test["due"]) - timedelta(days=1)
        for tid in next_test["topics"]:
            place(item("revise", tid, "test_topic"), t, max(before, t))
    for w in store.weakest(pid, limit=20):
        if w["score"] < NEEDS_WORK:
            place(item("practice", w["topic_id"], "weak_idea", w["idea_id"]), t)
    started = {r["topic_id"] for r in conn.execute(
        "SELECT DISTINCT topic_id FROM lesson_sessions WHERE profile_id = ?", (pid,))}
    for topic in cat.class_topics(profile.klass, profile.medium):
        if topic["id"] not in started:
            if place(item("new", topic["id"], "next_in_book"), t):
                break
    week_start = t - timedelta(days=t.weekday())
    lo = datetime(week_start.year, week_start.month, week_start.day, tzinfo=IST).timestamp()
    s = store.summary(pid, lo, until=_now(now) + 1, now=now)
    settings = family_settings(conn, profile.family_id)
    planned = sum(len(v) for v in plan.values())
    note = None
    if planned == 0:
        note = ("No plan yet: there are no revisions due, no ideas that need practice and no new "
                "topics for this class in the books yet. Ask about a topic and the plan will fill in.")
    return {"next_test": next_test,
            "week": [{"date": d.isoformat(), "items": plan[d]} for d in days],
            "this_week": {"minutes": round(s["minutes"]), "sessions": s["sessions"],
                          "ideas_covered": s["ideas"]["covered"],
                          "goal_minutes": settings["daily_minutes"] * 7 if settings["daily_minutes"] else None},
            "note": note}
