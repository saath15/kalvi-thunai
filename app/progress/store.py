"""Progress store: what each student practised, explained and still finds hard.

One class over a sqlite3 connection (see app/db.py migration 4). The teach-back brain writes to
it (start_session, record_idea, record_gap, schedule_revisits) and the reports read from it
(summary, weakest, mastery_for, due_revisits, streak). Times are Unix seconds (float); pass `now`
in tests. Nothing here stores audio, only the transcript quote that proved an idea.

Mastery per idea is a score in [0, 1] that moves gently and never punishes a bad day:
    covered  -> halfway to 1.0         (explained it)
    partly   -> up toward 0.5 only     (never lowers a score above 0.5)
    missing  -> x0.85 but never below 0.1 once the student has tried
A score of 0.7 or more counts as "strong", under 0.4 as "needs work".
"""

from __future__ import annotations

import sqlite3
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

REVISIT_DAYS = (3, 7, 21)
MASTERY_RULES = {"covered": "score += (1 - score) * 0.5",
                 "partly": "if score < 0.5: score += (0.5 - score) * 0.25",
                 "missing": "score = max(0.1, score * 0.85)"}
STRONG, NEEDS_WORK = 0.7, 0.4
IST_OFFSET_S = 19800  # streak days are counted in Indian time by default
DAY = 86400.0
KINDS = ("lesson", "revisit", "doubt", "revision", "prerequisite", "exam_answer", "exercise")
STATUSES = ("covered", "partly", "missing")


def _now(now: Optional[float]) -> float:
    return time.time() if now is None else float(now)


def next_score(score: float, status: str) -> float:
    if status == "covered":
        return score + (1.0 - score) * 0.5
    if status == "partly":
        return score + (0.5 - score) * 0.25 if score < 0.5 else score
    if status == "missing":
        return max(0.1, score * 0.85)
    raise ValueError(f"unknown status {status!r}")


class ProgressStore:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    # ---- writing --------------------------------------------------------------------------
    def start_session(self, profile_id: int, topic_id: str, kind: str = "lesson",
                      now: Optional[float] = None) -> int:
        if kind not in KINDS:
            raise ValueError(f"unknown session kind {kind!r}")
        cur = self.conn.execute(
            "INSERT INTO lesson_sessions (profile_id, topic_id, kind, started_at) VALUES (?, ?, ?, ?)",
            (profile_id, topic_id, kind, _now(now)))
        self.conn.commit()
        return int(cur.lastrowid)

    def end_session(self, session_id: int, now: Optional[float] = None) -> float:
        """Close a session and store its length in seconds (capped at 3 hours, so a phone left on
        a table does not count as study time)."""
        row = self.conn.execute("SELECT started_at FROM lesson_sessions WHERE id = ?",
                                (session_id,)).fetchone()
        if row is None:
            raise KeyError(session_id)
        end = _now(now)
        seconds = max(0.0, min(end - row["started_at"], 3 * 3600.0))
        self.conn.execute("UPDATE lesson_sessions SET ended_at = ?, seconds = ? WHERE id = ?",
                          (end, seconds, session_id))
        self.conn.commit()
        return seconds

    def record_idea(self, session_id: int, idea_id: str, status: str, evidence: Optional[str] = None,
                    probe_attempts: int = 0, now: Optional[float] = None) -> float:
        """Store one scored idea for a session and update that idea's mastery. Returns the score."""
        if status not in STATUSES:
            raise ValueError(f"unknown status {status!r}")
        sess = self.conn.execute("SELECT profile_id, topic_id FROM lesson_sessions WHERE id = ?",
                                 (session_id,)).fetchone()
        if sess is None:
            raise KeyError(session_id)
        ts = _now(now)
        pid, topic = sess["profile_id"], sess["topic_id"]
        self.conn.execute(
            "INSERT INTO idea_results (session_id, profile_id, topic_id, idea_id, status, evidence,"
            " probe_attempts, ts) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (session_id, pid, topic, idea_id, status, evidence, int(probe_attempts), ts))
        old = self.conn.execute("SELECT score, attempts FROM mastery WHERE profile_id = ? AND idea_id = ?",
                                (pid, idea_id)).fetchone()
        score = next_score(old["score"] if old else 0.0, status)
        self.conn.execute(
            "INSERT INTO mastery (profile_id, idea_id, topic_id, score, last_status, attempts, updated_at)"
            " VALUES (?, ?, ?, ?, ?, 1, ?)"
            " ON CONFLICT(profile_id, idea_id) DO UPDATE SET score = excluded.score,"
            " last_status = excluded.last_status, attempts = attempts + 1, updated_at = excluded.updated_at",
            (pid, idea_id, topic, round(score, 4), status, ts))
        self.conn.commit()
        return score

    def schedule_revisits(self, profile_id: int, topic_id: str, now: Optional[float] = None) -> list[int]:
        """Plan the 3, 7 and 21 day revisits for a topic. Pending ones are replaced, done ones kept."""
        t = _now(now)
        self.conn.execute("DELETE FROM revisits WHERE profile_id = ? AND topic_id = ? AND done_at IS NULL",
                          (profile_id, topic_id))
        ids = []
        for days in REVISIT_DAYS:
            cur = self.conn.execute(
                "INSERT INTO revisits (profile_id, topic_id, interval_days, due_at) VALUES (?, ?, ?, ?)",
                (profile_id, topic_id, days, t + days * DAY))
            ids.append(int(cur.lastrowid))
        self.conn.commit()
        return ids

    def complete_revisit(self, revisit_id: int, now: Optional[float] = None) -> None:
        self.conn.execute("UPDATE revisits SET done_at = ? WHERE id = ?", (_now(now), revisit_id))
        self.conn.commit()

    def record_gap(self, profile_id: int, topic_id: str, idea_id: str, prerequisite_topic: str,
                   now: Optional[float] = None) -> int:
        """Note that a weak idea traced back to an earlier topic (the early-class gap)."""
        cur = self.conn.execute(
            "INSERT INTO gaps (profile_id, topic_id, idea_id, prerequisite_topic, found_at)"
            " VALUES (?, ?, ?, ?, ?)", (profile_id, topic_id, idea_id, prerequisite_topic, _now(now)))
        self.conn.commit()
        return int(cur.lastrowid)

    def fix_gap(self, gap_id: int, now: Optional[float] = None) -> None:
        self.conn.execute("UPDATE gaps SET fixed_at = ? WHERE id = ?", (_now(now), gap_id))
        self.conn.commit()

    def record_ladder_level(self, profile_id: int, idea_id: str, level: int, understood: bool,
                            now: Optional[float] = None) -> int:
        """Note the explanation-ladder level (1-4) at which a check answer was scored."""
        if not 1 <= int(level) <= 4:
            raise ValueError("level must be 1 to 4")
        cur = self.conn.execute(
            "INSERT INTO ladder_levels (profile_id, idea_id, level, understood, ts) VALUES (?, ?, ?, ?, ?)",
            (profile_id, str(idea_id)[:200], int(level), 1 if understood else 0, _now(now)))
        self.conn.commit()
        return int(cur.lastrowid)

    def best_level(self, profile_id: int, recent: int = 20) -> int:
        """The ladder level that most often worked lately (ties go to the lower level), else 1."""
        rows = self.conn.execute(
            "SELECT level FROM ladder_levels WHERE profile_id = ? AND understood = 1"
            " ORDER BY ts DESC LIMIT ?", (profile_id, int(recent))).fetchall()
        if not rows:
            return 1
        counts: dict[int, int] = {}
        for r in rows:
            counts[r["level"]] = counts.get(r["level"], 0) + 1
        return min(counts, key=lambda lv: (-counts[lv], lv))

    # ---- reading --------------------------------------------------------------------------
    def mastery_for(self, profile_id: int, topic_id: Optional[str] = None) -> list[dict[str, Any]]:
        q = "SELECT idea_id, topic_id, score, last_status, attempts, updated_at FROM mastery WHERE profile_id = ?"
        args: list[Any] = [profile_id]
        if topic_id is not None:
            q += " AND topic_id = ?"
            args.append(topic_id)
        return [dict(r) for r in self.conn.execute(q + " ORDER BY topic_id, idea_id", args)]

    def weakest(self, profile_id: int, limit: int = 5, topic_ids: Optional[list[str]] = None
                ) -> list[dict[str, Any]]:
        """The ideas with the lowest mastery first (only ideas the student has tried)."""
        q = "SELECT idea_id, topic_id, score, last_status, attempts FROM mastery WHERE profile_id = ?"
        args: list[Any] = [profile_id]
        if topic_ids:
            q += " AND topic_id IN (%s)" % ",".join("?" * len(topic_ids))
            args += list(topic_ids)
        q += " ORDER BY score ASC, updated_at ASC LIMIT ?"
        args.append(int(limit))
        return [dict(r) for r in self.conn.execute(q, args)]

    def due_revisits(self, profile_id: int, now: Optional[float] = None) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT id, topic_id, interval_days, due_at FROM revisits"
            " WHERE profile_id = ? AND done_at IS NULL AND due_at <= ? ORDER BY due_at",
            (profile_id, _now(now)))
        return [dict(r) for r in rows]

    def open_gaps(self, profile_id: int) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT id, topic_id, idea_id, prerequisite_topic, found_at FROM gaps"
            " WHERE profile_id = ? AND fixed_at IS NULL ORDER BY found_at", (profile_id,))
        return [dict(r) for r in rows]

    def streak(self, profile_id: int, now: Optional[float] = None, tz_offset_s: int = IST_OFFSET_S) -> int:
        """Days in a row with at least one session, ending today (or yesterday, so the streak is
        not lost before today's practice)."""
        tz = timezone(timedelta(seconds=tz_offset_s))
        today = datetime.fromtimestamp(_now(now), tz).date()
        days = {datetime.fromtimestamp(r["started_at"], tz).date() for r in self.conn.execute(
            "SELECT started_at FROM lesson_sessions WHERE profile_id = ?", (profile_id,))}
        day = today if today in days else today - timedelta(days=1)
        count = 0
        while day in days:
            count += 1
            day -= timedelta(days=1)
        return count

    def summary(self, profile_id: int, since: float, until: Optional[float] = None,
                now: Optional[float] = None) -> dict[str, Any]:
        """Numbers for a report over [since, until): minutes, topics, idea results, gaps, streak."""
        end = _now(until if until is not None else now)
        sess = self.conn.execute(
            "SELECT COUNT(*) n, COALESCE(SUM(seconds), 0) secs FROM lesson_sessions"
            " WHERE profile_id = ? AND started_at >= ? AND started_at < ?", (profile_id, since, end)).fetchone()
        topics = [r["topic_id"] for r in self.conn.execute(
            "SELECT DISTINCT topic_id FROM lesson_sessions WHERE profile_id = ? AND started_at >= ?"
            " AND started_at < ? AND kind IN ('lesson', 'revisit', 'revision') ORDER BY topic_id",
            (profile_id, since, end))]
        counts = {s: 0 for s in STATUSES}
        for r in self.conn.execute(
                "SELECT status, COUNT(*) n FROM idea_results WHERE profile_id = ? AND ts >= ? AND ts < ?"
                " GROUP BY status", (profile_id, since, end)):
            counts[r["status"]] = r["n"]
        gaps = self.conn.execute(
            "SELECT COUNT(*) found, COALESCE(SUM(fixed_at IS NOT NULL), 0) fixed FROM gaps"
            " WHERE profile_id = ? AND found_at >= ? AND found_at < ?", (profile_id, since, end)).fetchone()
        return {
            "sessions": sess["n"], "minutes": round(sess["secs"] / 60.0, 1), "topics": topics,
            "ideas": counts, "gaps_found": gaps["found"], "gaps_fixed": int(gaps["fixed"]),
            "streak_days": self.streak(profile_id, now=end),
        }
