"""The numbers behind the Home page: what was studied lately, per subject, and a few simple
charts. Real rows only (lesson sessions, idea results, mastery, chats); empty when there is none.

    subjects_overview(db, profile, data_dir)  recent units per subject, with progress
    charts(db, profile, data_dir)             minutes per day, ideas per subject, mastery, weekly growth
"""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

from ..book.booktree import BookTree
from ..book.store import BookStore
from ..pages.store import IST, today
from ..progress.store import NEEDS_WORK, STRONG, ProgressStore

SUBJECTS = ("science", "maths", "social", "english", "tamil")
_MEDIUM = {"english": "en", "tamil": "ta"}
BUCKET_LIMIT = 10


def _topics(data_dir: Path, klass: int) -> dict[str, dict]:
    """This class's science topics: unit number, title and how many ideas the pack has."""
    out = {}
    for topic in BookStore(data_dir).by_id.values():
        if topic.get("class") != klass or topic.get("chapter") is None:
            continue
        ideas = topic.get("key_ideas")
        count = len(ideas) if isinstance(ideas, list) else int(topic.get("ideas") or 0)
        out[topic["id"]] = {"unit_no": int(topic["chapter"]), "ideas": count,
                            "title": topic.get("title_en", topic["id"])}
    return out


def _book_class(tree: BookTree, klass: int, subject: str) -> Optional[int]:
    below = [c for c in tree.classes(subject) if c <= klass]
    return max(below) if below else None


def _opened(db: sqlite3.Connection, profile_id: int, topics: dict[str, dict]) -> dict[int, dict]:
    """unit number -> when it was last opened and at which topic, from lessons and chats."""
    seen: dict[int, dict] = {}

    def note(unit: int, at: float, topic_id: Optional[str]) -> None:
        old = seen.get(unit)
        if old is None or at > old["at"]:
            seen[unit] = {"at": at, "topic_id": topic_id or (old or {}).get("topic_id")}
        elif topic_id and not old.get("topic_id"):
            old["topic_id"] = topic_id

    for row in db.execute("SELECT topic_id, started_at FROM lesson_sessions WHERE profile_id = ?"
                          " ORDER BY started_at DESC LIMIT 200", (profile_id,)):
        topic = topics.get(row["topic_id"])
        if topic:
            note(topic["unit_no"], row["started_at"], row["topic_id"])
    for row in db.execute("SELECT t.ts AS ts, t.meta AS meta FROM history_turns t JOIN history_sessions s"
                          " ON s.id = t.session_id WHERE s.profile_id = ? AND t.meta IS NOT NULL"
                          " ORDER BY t.ts DESC LIMIT 200", (profile_id,)):
        try:
            nodes = (json.loads(row["meta"]) or {}).get("book") or []
        except (ValueError, AttributeError):
            continue
        for node in nodes:
            topic = topics.get(str(node.get("topic_id") or ""))
            unit = topic["unit_no"] if topic else node.get("unit_no")
            if isinstance(unit, int) and (topic or node.get("class") in (None, _class_of(topics))):
                note(unit, row["ts"], node.get("topic_id") if topic else None)
    return seen


def _class_of(topics: dict[str, dict]) -> Optional[int]:
    first = next(iter(topics), "")
    digits = first[1:].split("-")[0]
    return int(digits) if digits.isdigit() else None


def _explained(db: sqlite3.Connection, profile_id: int) -> dict[str, set]:
    """topic id -> ideas the student has explained (strong enough in mastery)."""
    out: dict[str, set] = {}
    for row in db.execute("SELECT topic_id, idea_id FROM mastery WHERE profile_id = ? AND score >= ?",
                          (profile_id, STRONG)):
        out.setdefault(row["topic_id"], set()).add(row["idea_id"])
    return out


def subjects_overview(db: sqlite3.Connection, profile: Any, data_dir: Path, limit: int = 3) -> dict:
    tree = BookTree(data_dir)
    medium = _MEDIUM.get(profile.medium, "en")
    explained = _explained(db, profile.id)
    cards = []
    for subject in SUBJECTS:
        klass = _book_class(tree, profile.klass, subject)
        if klass is None:
            cards.append({"subject": subject, "available": False, "class": profile.klass, "units_total": 0,
                          "units_touched": 0, "recent": [], "start_here": []})
            continue
        units = [u for _b, u in tree.units(klass, medium, subject)]
        topics = _topics(data_dir, klass) if subject == "science" else {}
        opened = _opened(db, profile.id, topics)

        def card(unit: dict, last: Optional[dict] = None) -> dict:
            mine = [tid for tid, t in topics.items() if t["unit_no"] == unit["no"]]
            total = sum(topics[t]["ideas"] for t in mine)
            done = sum(len(explained.get(t, ())) for t in mine)
            first = sorted(mine, key=lambda t: [int(x) if x.isdigit() else 0
                                                for x in t.split("-")[-1].split(".")])
            return {"unit_no": unit["no"], "title": unit["title"], "page": unit.get("page"),
                    "topic_id": (last or {}).get("topic_id") or (first[0] if first else None),
                    "progress": round(min(1.0, done / total), 3) if total else 0.0,
                    "last_opened": (last or {}).get("at")}

        by_no = {u["no"]: u for u in units}
        recent = sorted(((n, o) for n, o in opened.items() if n in by_no), key=lambda p: -p[1]["at"])
        cards.append({"subject": subject, "available": True, "class": klass, "units_total": len(units),
                      "units_touched": len(recent), "recent": [card(by_no[n], o) for n, o in recent[:limit]],
                      "start_here": [] if recent else [card(u) for u in units[:2]]})
    return {"subjects": cards}


def charts(db: sqlite3.Connection, profile: Any, data_dir: Path, now: Optional[float] = None) -> dict:
    now = time.time() if now is None else now
    day0 = today(now)

    def stamp(day) -> float:
        return datetime(day.year, day.month, day.day, tzinfo=IST).timestamp()

    seconds: dict[str, float] = {}
    for row in db.execute("SELECT started_at, seconds FROM lesson_sessions WHERE profile_id = ?"
                          " AND started_at >= ?", (profile.id, stamp(day0 - timedelta(days=13)))):
        key = datetime.fromtimestamp(row["started_at"], IST).date().isoformat()
        seconds[key] = seconds.get(key, 0.0) + float(row["seconds"] or 0)
    week = [day0 - timedelta(days=i) for i in range(6, -1, -1)]
    week_rows = [{"date": d.isoformat(), "day": d.strftime("%a"), "minutes": round(seconds.get(d.isoformat(), 0) / 60),
                  "is_today": d == day0} for d in week]
    last_week = sum(round(seconds.get((d - timedelta(days=7)).isoformat(), 0) / 60) for d in week)

    topics = _topics(data_dir, profile.klass)
    explained = _explained(db, profile.id)
    total = sum(t["ideas"] for t in topics.values())
    done = sum(len(ideas) for tid, ideas in explained.items() if tid in topics)
    tree = BookTree(data_dir)
    subjects = [{"subject": s, "explained": done if s == "science" else 0, "total": total if s == "science" else 0,
                 "available": _book_class(tree, profile.klass, s) is not None} for s in SUBJECTS]

    buckets: dict[str, list] = {"strong": [], "getting_there": [], "needs_practice": []}
    counts = {k: 0 for k in buckets}
    store = BookStore(data_dir)
    for row in db.execute("SELECT topic_id, idea_id, score FROM mastery WHERE profile_id = ? ORDER BY updated_at DESC",
                          (profile.id,)):
        name = "strong" if row["score"] >= STRONG else "needs_practice" if row["score"] < NEEDS_WORK \
            else "getting_there"
        counts[name] += 1
        title = store.by_id.get(row["topic_id"], {}).get("title_en", row["topic_id"])
        if len(buckets[name]) < BUCKET_LIMIT and not any(b["topic_id"] == row["topic_id"] for b in buckets[name]):
            buckets[name].append({"topic_id": row["topic_id"], "title": title})

    monday = day0 - timedelta(days=day0.weekday())
    weekly = []
    for back in range(5, -1, -1):
        start = monday - timedelta(weeks=back)
        count = db.execute("SELECT COUNT(DISTINCT idea_id) FROM idea_results WHERE profile_id = ?"
                           " AND status = 'covered' AND ts >= ? AND ts < ?",
                           (profile.id, stamp(start), stamp(start + timedelta(weeks=1)))).fetchone()[0]
        weekly.append({"week_start": start.isoformat(), "explained": int(count)})

    return {"today": day0.isoformat(), "streak": ProgressStore(db).streak(profile.id, now=now),
            "week": week_rows, "week_minutes_total": sum(r["minutes"] for r in week_rows),
            "last_week_minutes": last_week, "subjects": subjects, "mastery": counts, "buckets": buckets,
            "weekly": weekly}
