"""Per-student history: sessions (lesson, doubt, talk, revision), their turns, summaries,
follow-ups, full-text search and the short memory brief the talk prompt carries.

Only text is stored, and personal details (phone numbers, emails, links, long numbers) are
redacted with app.security.sanitize.strip_pii before anything is written. Nothing here stores
audio. Rows cascade with the profile; prune() drops sessions older than 12 months.
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

from ..security.sanitize import clean_text, strip_pii

KINDS = ("lesson", "doubt", "talk", "revision")
ROLES = ("student", "thunai")
RETENTION_DAYS = 365
IST = timezone(timedelta(seconds=19800))
MAX_TURN_CHARS = 1000
BRIEF_CHARS = 900  # about 300 tokens for mixed Tamil and English text


def _now(now: Optional[float]) -> float:
    return time.time() if now is None else float(now)


def _clean(text: str, limit: int) -> str:
    return strip_pii(clean_text(text or "", max_len=limit))


def day_label(ts: float, now: float) -> str:
    d = datetime.fromtimestamp(ts, IST).date()
    today = datetime.fromtimestamp(now, IST).date()
    if d == today:
        return "today"
    if d == today - timedelta(days=1):
        return "yesterday"
    return d.isoformat()


class HistoryStore:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    # ---- writing --------------------------------------------------------------------------
    def start_session(self, profile_id: int, kind: str, *, topic_id: Optional[str] = None,
                      title: Optional[str] = None, now: Optional[float] = None) -> int:
        if kind not in KINDS:
            raise ValueError(f"unknown history kind {kind!r}")
        cur = self.conn.execute(
            "INSERT INTO history_sessions (profile_id, kind, topic_id, title, started_at, last_activity)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (profile_id, kind, topic_id, _clean(title, 120) if title else None, _now(now), _now(now)))
        self.conn.commit()
        return int(cur.lastrowid)

    def add_turn(self, session_id: int, role: str, text: str, now: Optional[float] = None,
                 meta: Optional[dict] = None, via: Optional[str] = None) -> Optional[int]:
        """meta: the answer card JSON and the book node used, stored redacted, e.g.
        {"card": {...}, "book": [{"topic_id": "c8-3.8", "unit_no": 3, "page": 30}]}."""
        if role not in ROLES:
            raise ValueError(f"unknown role {role!r}")
        text = _clean(text, MAX_TURN_CHARS)
        if not text:
            return None
        row = self.conn.execute("SELECT profile_id FROM history_sessions WHERE id = ?",
                                (session_id,)).fetchone()
        if row is None:
            raise KeyError(session_id)
        meta_json = None
        if meta:
            meta_json = strip_pii(json.dumps(meta, ensure_ascii=False, default=str))[:20000]
        if via not in (None, "voice", "typed"):
            raise ValueError("via must be voice or typed")
        cur = self.conn.execute(
            "INSERT INTO history_turns (session_id, profile_id, role, text, ts, meta, via)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (session_id, row["profile_id"], role, text, _now(now), meta_json, via))
        self.conn.execute("UPDATE history_sessions SET last_activity = ? WHERE id = ?", (_now(now), session_id))
        self.conn.commit()
        return int(cur.lastrowid)

    def end_session(self, session_id: int, *, summarize: Optional[Callable[[list[dict]], dict]] = None,
                    now: Optional[float] = None) -> dict:
        """Close a session with a one-line summary and up to 3 follow-ups. `summarize` gets the
        turns and returns {"summary", "followups"}; without it (or if it fails) the summary is
        the student's first line. A session with no turns is deleted."""
        turns = self.turns(session_id)
        if not turns:
            self.conn.execute("DELETE FROM history_sessions WHERE id = ?", (session_id,))
            self.conn.commit()
            return {"summary": None, "followups": []}
        result: dict = {}
        if summarize is not None:
            try:
                result = summarize(turns) or {}
            except Exception:  # noqa: BLE001 - a missing summary must never lose the history
                result = {}
        summary = _clean(str(result.get("summary") or ""), 200)
        if not summary:
            first = next((t["text"] for t in turns if t["role"] == "student"), turns[0]["text"])
            summary = first[:120]
        follow = [_clean(str(f), 160) for f in (result.get("followups") or []) if str(f).strip()][:3]
        from .sessions import auto_title, units_from_turns
        row = self.conn.execute("SELECT title, title_by_student FROM history_sessions WHERE id = ?",
                                (session_id,)).fetchone()
        title = row["title"] if row and (row["title_by_student"] or row["title"]) else \
            auto_title(result.get("title"), turns)
        units = units_from_turns(turns)
        self.conn.execute("UPDATE history_sessions SET ended_at = ?, summary = ?, followups = ?, title = ?,"
                          " units = ? WHERE id = ?",
                          (_now(now), summary, json.dumps(follow, ensure_ascii=False), title,
                           json.dumps(units, ensure_ascii=False), session_id))
        self.conn.commit()
        return {"summary": summary, "followups": follow, "title": title}

    # ---- deleting -------------------------------------------------------------------------
    def delete_session(self, profile_id: int, session_id: int) -> bool:
        cur = self.conn.execute("DELETE FROM history_sessions WHERE id = ? AND profile_id = ?",
                                (session_id, profile_id))
        self.conn.commit()
        return cur.rowcount > 0

    def clear(self, profile_id: int) -> int:
        cur = self.conn.execute("DELETE FROM history_sessions WHERE profile_id = ?", (profile_id,))
        self.conn.commit()
        return cur.rowcount

    def prune(self, now: Optional[float] = None, days: int = RETENTION_DAYS) -> int:
        cur = self.conn.execute("DELETE FROM history_sessions WHERE started_at < ?",
                                (_now(now) - days * 86400.0,))
        from .sessions import AUDIO_DAYS
        self.conn.execute("DELETE FROM history_audio WHERE created_at < ?", (_now(now) - AUDIO_DAYS * 86400.0,))
        self.conn.commit()
        return cur.rowcount

    # ---- reading --------------------------------------------------------------------------
    def _session_dict(self, r: sqlite3.Row) -> dict:
        d = dict(r)
        try:
            d["followups"] = json.loads(d.get("followups") or "[]")
        except ValueError:
            d["followups"] = []
        return d

    def sessions(self, profile_id: int, *, kind: Optional[str] = None, limit: int = 20,
                 offset: int = 0, since: Optional[float] = None) -> list[dict]:
        q = ("SELECT id, kind, topic_id, title, started_at, ended_at, summary, followups,"
             " (SELECT COUNT(*) FROM history_turns t WHERE t.session_id = s.id) AS turns"
             " FROM history_sessions s WHERE profile_id = ?")
        args: list[Any] = [profile_id]
        if kind:
            q += " AND kind = ?"
            args.append(kind)
        if since is not None:
            q += " AND started_at >= ?"
            args.append(since)
        q += " ORDER BY started_at DESC, id DESC LIMIT ? OFFSET ?"
        args += [int(limit), int(offset)]
        return [self._session_dict(r) for r in self.conn.execute(q, args)]

    def session(self, profile_id: int, session_id: int) -> Optional[dict]:
        r = self.conn.execute(
            "SELECT id, kind, topic_id, title, started_at, ended_at, summary, followups"
            " FROM history_sessions WHERE id = ? AND profile_id = ?", (session_id, profile_id)).fetchone()
        if r is None:
            return None
        d = self._session_dict(r)
        d["turns"] = self.turns(session_id)
        return d

    def turns(self, session_id: int) -> list[dict]:
        out = []
        for r in self.conn.execute(
                "SELECT id, role, text, ts, meta FROM history_turns WHERE session_id = ?"
                " ORDER BY ts, id", (session_id,)):
            d = dict(r)
            try:
                d["meta"] = json.loads(d["meta"]) if d.get("meta") else None
            except ValueError:
                d["meta"] = None
            out.append(d)
        return out

    def search(self, profile_id: int, query: str, limit: int = 20) -> list[dict]:
        """Full-text search over turns and summaries (trigram index: any script, 3+ letters)."""
        terms = [t for t in re.findall(r"[\w஀-௿]+", clean_text(query or "", 200)) if len(t) >= 3]
        if not terms:
            return []
        match = " AND ".join('"' + t.replace('"', "") + '"' for t in terms[:6])
        rows = self.conn.execute(
            "SELECT f.session_id, f.turn_id, f.text, s.kind, s.started_at, s.summary"
            " FROM history_fts f JOIN history_sessions s ON s.id = f.session_id"
            " WHERE history_fts MATCH ? AND f.profile_id = ? AND s.profile_id = ?"
            " ORDER BY s.started_at DESC LIMIT ?", (match, profile_id, profile_id, int(limit)))
        return [{"session_id": r["session_id"], "turn_id": r["turn_id"], "text": r["text"][:300],
                 "kind": r["kind"], "started_at": r["started_at"], "summary": r["summary"]}
                for r in rows]

    def open_followups(self, profile_id: int, now: Optional[float] = None, days: int = 7) -> list[str]:
        out: list[str] = []
        for s in self.sessions(profile_id, limit=20, since=_now(now) - days * 86400.0):
            for f in s["followups"]:
                if f not in out:
                    out.append(f)
        return out[:5]

    def recall(self, profile_id: int, when: str = "any", about: Optional[str] = None,
               now: Optional[float] = None) -> list[dict]:
        """Sessions for "naan nethu enna padichen?": when = today | yesterday | week | any."""
        t = _now(now)
        today = datetime.fromtimestamp(t, IST).replace(hour=0, minute=0, second=0, microsecond=0)
        start, end = None, None
        if when == "today":
            start, end = today.timestamp(), t + 1
        elif when == "yesterday":
            start, end = (today - timedelta(days=1)).timestamp(), today.timestamp()
        elif when == "week":
            start, end = t - 7 * 86400.0, t + 1
        if about:
            ids = {h["session_id"] for h in self.search(profile_id, about, limit=50)}
            rows = [s for s in self.sessions(profile_id, limit=50) if s["id"] in ids]
        else:
            rows = self.sessions(profile_id, limit=50, since=start)
        if end is not None:
            rows = [s for s in rows if (start is None or s["started_at"] >= start) and s["started_at"] < end]
        return rows[:10]

    def memory_brief(self, profile_id: int, *, weak: Optional[list[str]] = None,
                     now: Optional[float] = None) -> str:
        """At most ~300 tokens: the last 5 summaries, open follow-ups of the last 7 days, and weak
        ideas. Data for the talk prompt (it goes inside a DATA fence there)."""
        t = _now(now)
        lines: list[str] = []
        for s in self.sessions(profile_id, limit=5):
            if s["summary"]:
                lines.append(f"- {day_label(s['started_at'], t)} ({s['kind']}): {s['summary']}")
        follow = self.open_followups(profile_id, now=t)
        if follow:
            lines.append("Open follow-ups: " + "; ".join(follow))
        if weak:
            lines.append("Ideas that need a little more practice: " + "; ".join(weak[:5]))
        text = "\n".join(lines)
        return text[:BRIEF_CHARS]

    def last_talk(self, profile_id: int, *, turns: int = 14, now: Optional[float] = None) -> str:
        """The latest conversation itself (not just its summary), so "what did I ask you?" has an answer."""
        rows = self.conn.execute(
            "SELECT role, text, ts FROM history_turns WHERE profile_id = ? AND session_id = ("
            " SELECT session_id FROM history_turns WHERE profile_id = ? ORDER BY ts DESC, id DESC LIMIT 1)"
            " ORDER BY ts DESC, id DESC LIMIT ?", (profile_id, profile_id, turns)).fetchall()
        if not rows:
            return ""
        day = day_label(rows[0]["ts"], _now(now))
        said = [f"  {'they' if r['role'] == 'student' else 'you'}: {' '.join(str(r['text']).split())[:200]}"
                for r in reversed(rows)]
        return f"The last conversation ({day}), word for word:\n" + "\n".join(said)
