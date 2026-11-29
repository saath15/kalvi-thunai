"""Glue between history and the live features: summaries, the talk memory hook, and recall.

    mem = TalkMemory(settings, profile)       # app/voice/talk.py keeps one per conversation
    mem.brief()                               # <= ~300 tokens for the system prompt (cached 60 s)
    mem.note(student_text, reply)             # records both turns (redacted)
    mem.close()                               # ends the session with a summary, in the background

    recall_text(conn, profile, when="yesterday")   # "naan nethu enna padichen?" from history
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable, Optional

from .store import HistoryStore, day_label

log = logging.getLogger(__name__)
MIN_TURNS_FOR_SUMMARY = 3

SUMMARY_TASK = """Summarise a short study conversation between a school student and their study helper.
Reply JSON only: {"title": "<3 to 5 word title for this chat>", "summary": "<one line, at most 20 words, what they studied or asked>", "followups": ["<at most 3 short things to come back to next time, from what was left unclear>"]}.
No names, phone numbers or personal details."""


def llm_summarize(turns: list[dict]) -> dict:
    """One cheap call through the shared client (Gemini only for a conversation behind the gate
    in app/provider.py; the summary thread carries that decision)."""
    from ..book import llm
    from ..security.policy import build_messages
    convo = "\n".join(f"{t['role']}: {t['text'][:300]}" for t in turns[-30:])
    msgs = build_messages(SUMMARY_TASK, {"CONVERSATION": convo}, "Summarise it now.")
    obj = llm.parse_json(llm.complete(msgs, json_mode=True, max_tokens=150, temperature=0.0,
                                      timeout=15.0).text)
    return obj if isinstance(obj, dict) else {}


def book_nodes(passages: list[dict]) -> list[dict]:
    """The book node(s) a reply used, from the passages handed to the model."""
    out = []
    for p in passages or []:
        node = {"topic_id": p.get("topic_id") or p.get("section_id"), "unit_no": p.get("unit_no"),
                "page": p.get("page") or p.get("printed_page"), "class": p.get("class")}
        node = {k: v for k, v in node.items() if v is not None}
        if node and node not in out:
            out.append(node)
    return out


def _p(profile: Any, name: str, alt: str = "") -> Any:
    if isinstance(profile, dict):
        return profile.get(name, profile.get(alt) if alt else None)
    return getattr(profile, name, getattr(profile, alt, None) if alt else None)


def weak_titles(conn, profile_id: int, data_dir) -> list[str]:
    try:
        from ..progress.store import STRONG, ProgressStore
        from ..reports.catalog import get_catalog
        cat = get_catalog(data_dir)
        out = []
        for r in ProgressStore(conn).weakest(profile_id, limit=5):
            if r["score"] < STRONG:
                idea = cat.idea(r["topic_id"], r["idea_id"])
                out.append(idea["idea_en"] if idea["known"] else r["idea_id"])
        return out
    except Exception:  # noqa: BLE001 - the brief works without progress
        return []


class TalkMemory:
    def __init__(self, settings: Any, profile: Any, *, kind: str = "talk",
                 summarize: Optional[Callable[[list[dict]], dict]] = llm_summarize,
                 ttl_s: float = 60.0) -> None:
        self.settings, self.profile, self.kind = settings, profile, kind
        self.summarize = summarize
        self.ttl_s = ttl_s
        self.session_id: Optional[int] = None
        self._brief: tuple[float, str] = (0.0, "")
        self._lock = threading.Lock()

    def _conn(self):
        from .. import db
        db.ensure_migrated(self.settings.db_file)
        return db.connect(self.settings.db_file)

    @property
    def profile_id(self) -> Optional[int]:
        return _p(self.profile, "id")

    def brief(self) -> str:
        pid = self.profile_id
        if pid is None:
            return ""
        at, text = self._brief
        if time.monotonic() - at < self.ttl_s:
            return text
        try:
            conn = self._conn()
            try:
                store = HistoryStore(conn)
                text = store.memory_brief(pid, weak=weak_titles(conn, pid, self.settings.data_dir))
                said = store.last_talk(pid)  # the latest conversation itself, not only its summary
                text = f"{text}{chr(10)}{said}".strip() if said else text
            finally:
                conn.close()
        except Exception:  # noqa: BLE001 - talking works without memory
            log.warning("memory brief unavailable", exc_info=True)
            text = ""
        self._brief = (time.monotonic(), text)
        return text

    def note(self, student_text: str, reply: str, meta: Optional[dict] = None, *,
             via: str = "voice") -> Optional[int]:
        """Record one exchange and return Thunai's turn id (for save_reply_audio), or None.

        meta (optional) goes on Thunai's turn: {"card": ..., "book": [...]}. via is how the
        student said it: "voice" or "typed". The session is chosen by app.history.sessions:
        a requested resume, a requested new session, else the running one; after 30 minutes
        without a turn a new session starts.
        """
        pid = self.profile_id
        if pid is None:
            return None
        from .sessions import IDLE_S, open_session_for
        with self._lock:
            try:
                conn = self._conn()
                try:
                    store = HistoryStore(conn)
                    if self.session_id is not None:
                        row = conn.execute("SELECT last_activity FROM history_sessions WHERE id = ?",
                                           (self.session_id,)).fetchone()
                        if row is None or time.time() - (row["last_activity"] or 0) > IDLE_S:
                            self.close(background=True)  # idle: this one ends, a new one starts
                    if self.session_id is None:
                        self.session_id = open_session_for(conn, pid, self.kind)
                    if student_text:
                        store.add_turn(self.session_id, "student", student_text, via=via)
                    if reply:
                        return store.add_turn(self.session_id, "thunai", reply, meta=meta, via="voice")
                finally:
                    conn.close()
            except Exception:  # noqa: BLE001 - history must never break a conversation
                log.warning("history note failed", exc_info=True)
        return None

    def save_reply_audio(self, turn_id: Optional[int], pcm: bytes, sample_rate: int) -> Optional[dict]:
        """Thunai's spoken reply for the turn note() returned (never the child's voice)."""
        if turn_id is None:
            return None
        from . import save_reply_audio
        return save_reply_audio(turn_id, pcm, sample_rate, db_file=self.settings.db_file)

    def close(self, *, background: bool = True) -> None:
        sid, self.session_id = self.session_id, None
        if sid is None:
            return

        def work() -> None:
            try:
                conn = self._conn()
                try:
                    store = HistoryStore(conn)
                    asked = sum(1 for t in store.turns(sid) if t["role"] == "student")
                    # A short chat is summed up by its own first line; the model call is only
                    # worth it (and paid) once there are a few exchanges to condense.
                    fn = self.summarize if asked >= MIN_TURNS_FOR_SUMMARY else None
                    store.end_session(sid, summarize=fn)
                finally:
                    conn.close()
            except Exception:  # noqa: BLE001
                log.warning("history close failed", exc_info=True)

        if background:
            from .. import provider

            provider.start_thread(work, name="history-summary")  # same provider as the conversation
        else:
            work()


RECALL = {
    "tamil": {"found": "{when} நாம படிச்சது: {items}.", "other": "{when} நாம எதுவும் படிக்கல. கடைசியா {day}: {items}.",
              "first": "இதுதான் நம்ம முதல் படிப்பு! இன்னைக்கு என்ன படிக்கலாம்?",
              "today": "இன்னைக்கு", "yesterday": "நேத்து", "week": "இந்த வாரம்", "any": "இதுவரை"},
    "tanglish": {"found": "{when} நாம படிச்சது: {items}.", "other": "{when} நாம எதுவும் படிக்கல. Last-ஆ {day}: {items}.",
                 "first": "இதுதான் நம்ம first session! இன்னைக்கு என்ன படிக்கலாம்?",
                 "today": "இன்னைக்கு", "yesterday": "நேத்து", "week": "இந்த week", "any": "இதுவரை"},
    "english": {"found": "{when} we studied: {items}.", "other": "We didn't study {when}. Last time, {day}: {items}.",
                "first": "This is our first session together! What shall we study today?",
                "today": "today", "yesterday": "yesterday", "week": "this week", "any": "so far"},
}


def recall_text(conn, profile: Any, when: str = "any", about: Optional[str] = None,
                now: Optional[float] = None) -> dict:
    """A spoken answer from history, never "I don't remember"."""
    talk = _p(profile, "talk_language") or "tamil"
    t = RECALL.get(talk, RECALL["tamil"])
    pid = _p(profile, "id")
    store = HistoryStore(conn)
    when = when if when in ("today", "yesterday", "week", "any") else "any"
    rows = store.recall(pid, when, about, now=now)
    now_ = time.time() if now is None else now

    def items(rs):
        return "; ".join(r["summary"] or r["title"] or r["kind"] for r in rs[:3])

    if rows:
        text = t["found"].replace("{when}", t[when]).replace("{items}", items(rows))
    else:
        last = store.sessions(pid, limit=3)
        last = [r for r in last if r["summary"]]
        if last:
            day = day_label(last[0]["started_at"], now_)
            day = t.get(day, day)
            text = (t["other"].replace("{when}", t[when]).replace("{day}", day)
                    .replace("{items}", items(last[:1])))
        else:
            text = t["first"]
    text = text[0].upper() + text[1:] if text and text[0].isascii() else text
    return {"when": when, "text": text, "sessions": rows}
