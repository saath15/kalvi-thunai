"""History as chats: session list and detail, live polling, titles, unit chips, pin, rename,
resume, a new session on request, and Thunai's reply audio (docs/api-sessions.md).

Plain functions over one sqlite3 connection, always scoped to one profile. The voice code calls
`resume_context` (what to continue) and `save_reply_audio` (Thunai's spoken reply, never the
child's voice). Audio is Opus in Ogg when an ffmpeg binary is already on the machine, otherwise
WAV capped at 1 MB; it is kept 30 days and deleted with its turn, session or profile.
"""

from __future__ import annotations

import io
import json
import re
import shutil
import sqlite3
import subprocess
import time
import wave
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional

IDLE_S = 30 * 60           # a new session starts after 30 minutes without a turn
AUDIO_DAYS = 30
WAV_CAP_BYTES = 1_000_000
IST = timezone(timedelta(seconds=19800))
_UNIT = re.compile(r"^c\d+-(\d+)\.")


class SessionError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


# ---- titles, chips --------------------------------------------------------------------------

def auto_title(model_title: Any, turns: list[dict]) -> str:
    """3-5 words: the summary call's title, else the student's first line (first 5 words)."""
    from ..security.sanitize import clean_text, strip_pii
    words = strip_pii(clean_text(str(model_title or ""), 80)).split()
    if 2 <= len(words) <= 7:
        return " ".join(words[:5])
    # a greeting or one word ("Hi.") is not a topic: the first line with at least three words is,
    # otherwise the longest line of two or more, otherwise "Chat" (no phrase list: only length)
    lines = [str(t.get("text") or "") for t in turns if t.get("role") == "student"]
    pick = next((x for x in lines if len(x.split()) >= 3), None)
    if pick is None:
        longest = max(lines, key=lambda x: len(x.split()), default="")
        pick = longest if len(longest.split()) >= 2 else ""
    return " ".join(strip_pii(clean_text(pick, 80)).split()[:5]) or "Chat"


def units_from_turns(turns: list[dict], catalog: Any = None) -> list[dict]:
    """Unit chips from the book nodes the session used, in the order first used."""
    out: list[dict] = []
    seen: set[int] = set()
    for t in turns:
        for node in ((t.get("meta") or {}).get("book") or []):
            unit = node.get("unit_no")
            if unit is None and node.get("topic_id"):
                m = _UNIT.match(str(node["topic_id"]))
                unit = int(m.group(1)) if m else None
            try:
                unit = int(unit) if unit is not None else None
            except (TypeError, ValueError):
                unit = None
            if unit is None or unit in seen:
                continue
            seen.add(unit)
            title = None
            if catalog is not None and node.get("topic_id"):
                topic = catalog.topic(node["topic_id"])
                title = (topic or {}).get("chapter_title")
            out.append({"unit_no": unit, "title": title})
    return out


# ---- choosing the session for the next turn -------------------------------------------------

def request_new(conn: sqlite3.Connection, profile_id: int, now: Optional[float] = None) -> None:
    conn.execute("INSERT INTO history_next (profile_id, mode, session_id, requested_at) VALUES (?, 'new', NULL, ?)"
                 " ON CONFLICT(profile_id) DO UPDATE SET mode = 'new', session_id = NULL,"
                 " requested_at = excluded.requested_at", (profile_id, _now(now)))
    conn.commit()


def request_resume(conn: sqlite3.Connection, profile_id: int, session_id: int,
                   now: Optional[float] = None) -> None:
    _own(conn, profile_id, session_id)
    conn.execute("INSERT INTO history_next (profile_id, mode, session_id, requested_at) VALUES (?, 'resume', ?, ?)"
                 " ON CONFLICT(profile_id) DO UPDATE SET mode = 'resume', session_id = excluded.session_id,"
                 " requested_at = excluded.requested_at", (profile_id, session_id, _now(now)))
    conn.commit()


def resume_context(conn: sqlite3.Connection, profile_id: int, now: Optional[float] = None) -> dict:
    """What the next talk connection should do, for the voice code:
    {"mode": "resume", "session_id", "turns": last 8 [{role, text}], "book_node"} after a resume
    request; {"mode": "new"} after a new-session request; else {"mode": "auto"} (the running
    session if it had a turn in the last 30 minutes, otherwise a new one)."""
    row = conn.execute("SELECT mode, session_id FROM history_next WHERE profile_id = ?", (profile_id,)).fetchone()
    if row is None:
        return {"mode": "auto"}
    if row["mode"] == "new" or row["session_id"] is None:
        return {"mode": "new"}
    turns = conn.execute("SELECT role, text, meta FROM history_turns WHERE session_id = ? AND profile_id = ?"
                         " ORDER BY ts DESC, id DESC LIMIT 8", (row["session_id"], profile_id)).fetchall()
    node = None
    for t in turns:
        try:
            book = (json.loads(t["meta"]) if t["meta"] else {}).get("book") or []
        except ValueError:
            book = []
        if book:
            node = book[0]
            break
    return {"mode": "resume", "session_id": row["session_id"],
            "turns": [{"role": t["role"], "text": t["text"]} for t in reversed(turns)], "book_node": node}


def open_session_for(conn: sqlite3.Connection, profile_id: int, kind: str = "talk",
                     now: Optional[float] = None) -> int:
    """The session id the next turn goes to (and clears a pending resume or new request)."""
    from .store import HistoryStore
    t = _now(now)
    ctx = resume_context(conn, profile_id, now=t)
    conn.execute("DELETE FROM history_next WHERE profile_id = ?", (profile_id,))
    conn.commit()
    if ctx["mode"] == "resume":
        conn.execute("UPDATE history_sessions SET ended_at = NULL, last_activity = ? WHERE id = ?",
                     (t, ctx["session_id"]))
        conn.commit()
        return int(ctx["session_id"])
    if ctx["mode"] == "auto":
        row = conn.execute("SELECT id FROM history_sessions WHERE profile_id = ? AND kind = ?"
                           " AND last_activity >= ? ORDER BY last_activity DESC LIMIT 1",
                           (profile_id, kind, t - IDLE_S)).fetchone()
        if row is not None:
            conn.execute("UPDATE history_sessions SET ended_at = NULL WHERE id = ?", (row["id"],))
            conn.commit()
            return int(row["id"])
    return HistoryStore(conn).start_session(profile_id, kind, now=t)


# ---- audio ----------------------------------------------------------------------------------

def _wav(pcm: bytes, rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


def encode_reply(pcm: bytes, sample_rate: int) -> tuple[str, bytes]:
    """(mime, bytes): Opus in Ogg when ffmpeg is already installed, else capped WAV."""
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        try:
            done = subprocess.run(
                [ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "s16le", "-ar", str(int(sample_rate)),
                 "-ac", "1", "-i", "pipe:0", "-c:a", "libopus", "-b:a", "24k", "-f", "ogg", "pipe:1"],
                input=pcm, capture_output=True, timeout=15, check=True)
            if done.stdout:
                return "audio/ogg", done.stdout
        except (OSError, subprocess.SubprocessError):
            pass
    room = WAV_CAP_BYTES - 44
    pcm = pcm[: room - (room % 2)]
    return "audio/wav", _wav(pcm, int(sample_rate))


def save_reply_audio(conn: sqlite3.Connection, turn_id: int, pcm: bytes, sample_rate: int,
                     now: Optional[float] = None) -> Optional[dict]:
    """Store Thunai's spoken reply (16-bit mono PCM) for one of Thunai's turns. Returns
    {"mime", "bytes", "duration_ms"} or None when the turn is not Thunai's or there is no audio.
    Never call this with the child's voice."""
    if not pcm or not sample_rate:
        return None
    row = conn.execute("SELECT profile_id, role FROM history_turns WHERE id = ?", (turn_id,)).fetchone()
    if row is None or row["role"] != "thunai":
        return None
    duration_ms = int(len(pcm) / 2 / int(sample_rate) * 1000)
    mime, data = encode_reply(bytes(pcm), int(sample_rate))
    conn.execute("INSERT INTO history_audio (turn_id, profile_id, mime, data, duration_ms, created_at)"
                 " VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(turn_id) DO UPDATE SET mime = excluded.mime,"
                 " data = excluded.data, duration_ms = excluded.duration_ms, created_at = excluded.created_at",
                 (turn_id, row["profile_id"], mime, data, duration_ms, _now(now)))
    conn.commit()
    return {"mime": mime, "bytes": len(data), "duration_ms": duration_ms}


def turn_audio(conn: sqlite3.Connection, profile_id: int, turn_id: int,
               now: Optional[float] = None) -> Optional[tuple[str, bytes]]:
    row = conn.execute("SELECT mime, data FROM history_audio WHERE turn_id = ? AND profile_id = ?"
                       " AND created_at >= ?", (turn_id, profile_id, _now(now) - AUDIO_DAYS * 86400.0)).fetchone()
    return (row["mime"], bytes(row["data"])) if row else None


# ---- reading --------------------------------------------------------------------------------

def _now(now: Optional[float]) -> float:
    return time.time() if now is None else float(now)


def _own(conn: sqlite3.Connection, profile_id: int, session_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM history_sessions WHERE id = ? AND profile_id = ?",
                       (session_id, profile_id)).fetchone()
    if row is None:
        raise SessionError("not_found", "No such session.")
    return row


def _item(conn: sqlite3.Connection, r: sqlite3.Row) -> dict:
    n = conn.execute("SELECT COUNT(*), MAX(ts) FROM history_turns WHERE session_id = ?", (r["id"],)).fetchone()
    last = r["last_activity"] or n[1] or r["started_at"]
    end = r["ended_at"] or last
    try:
        units = json.loads(r["units"] or "[]")
        follow = json.loads(r["followups"] or "[]")
    except ValueError:
        units, follow = [], []
    return {"id": r["id"], "title": r["title"], "kind": r["kind"], "subject": r["subject"],
            "units": units, "pinned": bool(r["pinned"]), "started_at": r["started_at"],
            "last_activity": last, "ended_at": r["ended_at"], "live": r["ended_at"] is None,
            "turns": n[0], "duration_s": max(0, int(end - r["started_at"])), "summary": r["summary"],
            "followups": follow}


def list_sessions(conn: sqlite3.Connection, profile_id: int, *, query: Optional[str] = None,
                  subject: Optional[str] = None, start: Optional[str] = None,
                  cursor: Optional[str] = None, limit: int = 20) -> dict:
    from .store import HistoryStore
    limit = max(1, min(int(limit), 50))
    where = ["profile_id = ?", "pinned = 0"]
    args: list[Any] = [profile_id]
    if subject:
        where.append("subject = ?")
        args.append(subject)
    if start:
        try:
            d = date.fromisoformat(start)
        except ValueError as exc:
            raise SessionError("invalid", "from must be YYYY-MM-DD") from exc
        where.append("started_at >= ?")
        args.append(datetime(d.year, d.month, d.day, tzinfo=IST).timestamp())
    if query:
        ids = sorted({h["session_id"] for h in HistoryStore(conn).search(profile_id, query, limit=200)})
        if not ids:
            return {"pinned": [], "sessions": [], "next_cursor": None}
        where.append("id IN (" + ",".join("?" for _ in ids) + ")")  # placeholders only, values bound
        args += ids
    if cursor:
        try:
            ts_s, id_s = cursor.split(":", 1)
            ts, sid = float(ts_s), int(id_s)
        except ValueError as exc:
            raise SessionError("invalid", "bad cursor") from exc
        where.append("(started_at < ? OR (started_at = ? AND id < ?))")
        args += [ts, ts, sid]
    sql = ("SELECT * FROM history_sessions WHERE " + " AND ".join(where)
           + " ORDER BY started_at DESC, id DESC LIMIT ?")
    rows = conn.execute(sql, (*args, limit + 1)).fetchall()
    more = len(rows) > limit
    rows = rows[:limit]
    pinned: list[dict] = []
    if not cursor:
        pq = ["profile_id = ?", "pinned = 1"] + where[2:]
        pargs = args[1:]  # subject, from and query values, in the same order as where[2:]
        prow = conn.execute("SELECT * FROM history_sessions WHERE " + " AND ".join(pq)
                            + " ORDER BY last_activity DESC, id DESC LIMIT 50", (profile_id, *pargs)).fetchall()
        pinned = [_item(conn, r) for r in prow]
    nxt = f"{rows[-1]['started_at']}:{rows[-1]['id']}" if more and rows else None
    return {"pinned": pinned, "sessions": [_item(conn, r) for r in rows], "next_cursor": nxt}


def _turn(conn: sqlite3.Connection, t: sqlite3.Row, now: float) -> dict:
    try:
        meta = json.loads(t["meta"]) if t["meta"] else {}
    except ValueError:
        meta = {}
    audio = conn.execute("SELECT mime, duration_ms, created_at FROM history_audio WHERE turn_id = ?",
                         (t["id"],)).fetchone()
    expires = audio["created_at"] + AUDIO_DAYS * 86400.0 if audio else None
    return {"id": t["id"], "role": t["role"], "text": t["text"], "ts": t["ts"],
            "via": t["via"] or "voice", "card": meta.get("card"), "book": meta.get("book") or [],
            "audio": ({"url": f"/api/sessions/turns/{t['id']}/audio", "mime": audio["mime"],
                       "duration_ms": audio["duration_ms"], "expires_at": expires}
                      if audio and expires > now else None)}


def get_session(conn: sqlite3.Connection, profile_id: int, session_id: int, catalog: Any = None,
                now: Optional[float] = None) -> dict:
    r = _own(conn, profile_id, session_id)
    t = _now(now)
    out = _item(conn, r)
    rows = conn.execute("SELECT * FROM history_turns WHERE session_id = ? ORDER BY ts, id", (session_id,)).fetchall()
    out["turns"] = [_turn(conn, x, t) for x in rows]
    if not out["units"]:
        out["units"] = units_from_turns([{"meta": {"book": x["book"]}} for x in out["turns"]], catalog)
    end = r["ended_at"] or t
    ideas = []
    seen = set()
    for row in conn.execute("SELECT topic_id, idea_id, status FROM idea_results WHERE profile_id = ? AND ts >= ?"
                            " AND ts <= ? AND status IN ('covered', 'partly') ORDER BY ts",
                            (profile_id, r["started_at"], end)):
        key = (row["topic_id"], row["idea_id"])
        if key in seen:
            continue
        seen.add(key)
        idea = catalog.idea(row["topic_id"], row["idea_id"]) if catalog else {"idea_en": row["idea_id"], "idea_ta": None}
        ideas.append({"topic_id": row["topic_id"], "idea_id": row["idea_id"], "idea_en": idea["idea_en"],
                      "idea_ta": idea["idea_ta"], "status": row["status"]})
    out["ideas_learned"] = ideas
    return out


def turns_since(conn: sqlite3.Connection, profile_id: int, session_id: int, since: int,
                now: Optional[float] = None) -> dict:
    r = _own(conn, profile_id, session_id)
    rows = conn.execute("SELECT * FROM history_turns WHERE session_id = ? AND id > ? ORDER BY ts, id",
                        (session_id, int(since))).fetchall()
    item = _item(conn, r)
    return {"turns": [_turn(conn, x, _now(now)) for x in rows], "live": item["live"],
            "title": item["title"], "last_activity": item["last_activity"]}


def update_session(conn: sqlite3.Connection, profile_id: int, session_id: int, changes: dict) -> dict:
    from ..security.sanitize import clean_text, strip_pii
    _own(conn, profile_id, session_id)
    if "title" in changes and changes["title"] is not None:
        title = strip_pii(clean_text(str(changes["title"]), 60))
        if not title:
            raise SessionError("invalid", "title is required")
        conn.execute("UPDATE history_sessions SET title = ?, title_by_student = 1 WHERE id = ? AND profile_id = ?",
                     (title, session_id, profile_id))
    if "pinned" in changes and changes["pinned"] is not None:
        conn.execute("UPDATE history_sessions SET pinned = ? WHERE id = ? AND profile_id = ?",
                     (1 if changes["pinned"] else 0, session_id, profile_id))
    conn.commit()
    return _item(conn, _own(conn, profile_id, session_id))
