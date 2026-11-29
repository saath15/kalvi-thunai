"""'Try the demo family': a fresh per-browser family with two FICTIONAL students.

Kavya (Class 9) and Arun (Class 6) get a few days of plausible sample progress on real topics
from data/topics.json (titles and pages are the book's own; the scores are invented). Every
profile is flagged `sample` and every history entry starts with "Sample data", so no screen can
pass it off as a real child's work. Only used when KT_EVALUATION=1.
"""

from __future__ import annotations

import secrets
import sqlite3
import time
from pathlib import Path
from typing import Optional

from ..auth import store
from ..history.store import HistoryStore
from ..progress.store import ProgressStore
from ..reports.catalog import get_catalog

DAY = 86400.0
STUDENTS = (
    {"display_name": "Kavya", "klass": 9, "avatar": "leaf", "talk_language": "tanglish", "key": "kavya"},
    {"display_name": "Arun", "klass": 6, "avatar": "star", "talk_language": "tamil", "key": "arun"},
)
# (days ago, topic index, idea statuses, minutes) per student: a believable, uneven few days
PLAN = {
    "kavya": [(4, 0, ("covered", "partly", "missing", "covered"), 14),
              (3, 1, ("covered", "covered", "partly", "missing"), 11),
              (1, 0, ("covered", "covered", "partly", "covered"), 9),
              (0, 2, ("partly", "missing", "covered"), 8)],
    "arun": [(2, 0, ("covered", "missing", "partly"), 10),
             (1, 1, ("covered", "covered", "missing"), 7)],
}


def _username(db: sqlite3.Connection, key: str) -> str:
    while True:
        name = f"{key}{secrets.randbelow(900000) + 100000}"
        if not db.execute("SELECT 1 FROM profiles WHERE username = ?", (name,)).fetchone():
            return name


def _progress(db: sqlite3.Connection, pid: int, topics: list[dict], plan, now: float) -> None:
    ps = ProgressStore(db)
    hs = HistoryStore(db)
    for days_ago, ti, statuses, minutes in plan:
        if ti >= len(topics):
            continue
        topic = topics[ti]
        start = now - days_ago * DAY - 3600
        sid = ps.start_session(pid, topic["id"], now=start)
        ideas = [i for i in topic.get("key_ideas") or [] if isinstance(i, dict) and i.get("id")]
        for idea, status in zip(ideas, statuses):
            ps.record_idea(sid, idea["id"], status, now=start + 120)
        ps.end_session(sid, now=start + minutes * 60)
        ps.schedule_revisits(pid, topic["id"], now=start)
        h = hs.start_session(pid, "lesson", topic_id=topic["id"], title=topic.get("title_en"), now=start)
        hs.add_turn(h, "student", f"Sample data: a practice lesson on {topic.get('title_en')}.", now=start)
        hs.end_session(h, summarize=lambda t, title=topic.get("title_en"): {
            "summary": f"Sample data: studied {title}", "followups": []}, now=start + minutes * 60)
    prereq = next((t for t in topics if t.get("prerequisites")), None)
    if prereq and prereq.get("key_ideas"):
        ps.record_gap(pid, prereq["id"], prereq["key_ideas"][0]["id"], prereq["prerequisites"][0],
                      now=now - 3 * DAY)


def create_demo_family(db: sqlite3.Connection, data_dir: Path, now: Optional[float] = None) -> dict:
    """A new demo family with Kavya and Arun. Returns {family_id, parent_pin, profile_ids}."""
    now = time.time() if now is None else now
    pin = f"{secrets.randbelow(10000):04d}"
    cur = db.execute("INSERT INTO family (parent_pin_hash, created_at, demo, last_seen) VALUES (?, ?, 1, ?)",
                     (store.hash_secret(pin), store.iso_now(), now))
    family_id = int(cur.lastrowid)
    cat = get_catalog(data_dir)
    ids = []
    for s in STUDENTS:
        pid = store.create_profile(
            db, family_id=family_id, display_name=s["display_name"], username=_username(db, s["key"]),
            credential_type="password", secret=secrets.token_urlsafe(18), klass=s["klass"],
            school="Sample school (fictional)", board="TN_STATE_BOARD", medium="english",
            talk_language=s["talk_language"], avatar=s["avatar"], voice_speed=1.0)
        db.execute("UPDATE profiles SET sample = 1 WHERE id = ?", (pid,))
        db.commit()
        topics = [t for t in cat.class_topics(s["klass"], "english") if len(t.get("key_ideas") or []) >= 3]
        _progress(db, pid, topics[:3], PLAN[s["key"]], now)
        ids.append(pid)
    db.commit()
    return {"family_id": family_id, "parent_pin": pin, "profile_ids": ids}
