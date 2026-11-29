"""Per-student reports built from ProgressStore and the real topic catalog.

Rules: one student per report, never a comparison with anyone, never a rank. Wording is
encouraging ("needs a little more practice", never "failed"). Every tip is picked by a rule from
the student's own data and names the specific idea or topic it is about. Titles and pages come
from data/topics.json and data/packs only; anything missing is shown by its raw id.

Periods are rolling windows ending now: week = last 7 days, month = last 30 days, all = ever.
"""

from __future__ import annotations

import json
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from ..config import ROOT
from ..progress.store import IST_OFFSET_S, NEEDS_WORK, STRONG, ProgressStore
from .catalog import Catalog

PERIODS = {"week": 7, "month": 30, "all": None}
TIPS_FILE = ROOT / "data" / "tips.json"
IST = timezone(timedelta(seconds=IST_OFFSET_S))
MAX_TIPS = 4


@lru_cache(maxsize=1)
def tips_text() -> dict:
    return json.loads(TIPS_FILE.read_text(encoding="utf-8"))


def band(score: Optional[float]) -> str:
    if score is None:
        return "not_tried"
    if score >= STRONG:
        return "strong"
    if score < NEEDS_WORK:
        return "needs_practice"
    return "growing"


def label(key: str) -> dict:
    return dict(tips_text()["labels"][key])


def window(period: str, now: float) -> tuple[float, float]:
    if period not in PERIODS:
        raise ValueError(f"unknown period {period!r}")
    days = PERIODS[period]
    return (0.0 if days is None else now - days * 86400.0), now


def _iso(ts: Optional[float]) -> Optional[str]:
    return datetime.fromtimestamp(ts, IST).isoformat(timespec="seconds") if ts else None


def _p(profile: Any, name: str, alt: str = "") -> Any:
    if isinstance(profile, dict):
        return profile.get(name, profile.get(alt) if alt else None)
    return getattr(profile, name, getattr(profile, alt, None) if alt else None)


def profile_block(profile: Any) -> dict:
    return {"id": _p(profile, "id"), "display_name": _p(profile, "display_name"),
            "class": _p(profile, "klass", "class"), "medium": _p(profile, "medium"),
            "talk_language": _p(profile, "talk_language"), "avatar": _p(profile, "avatar"),
            "sample": bool(_p(profile, "sample"))}  # fictional evaluation demo student


def _idea_entry(cat: Catalog, row: dict) -> dict:
    card = cat.topic_card(row["topic_id"])
    idea = cat.idea(row["topic_id"], row["idea_id"])
    b = band(row["score"])
    return {"idea_id": row["idea_id"], "topic_id": row["topic_id"],
            "idea_en": idea["idea_en"], "idea_ta": idea["idea_ta"],
            "topic_title_en": card["title_en"], "topic_title_ta": card["title_ta"],
            "page": idea["page"], "score": round(float(row["score"]), 2),
            "last_status": row.get("last_status"), "band": b, "label": label(b),
            "known": idea["known"] and card["known"]}


def _gaps(conn: sqlite3.Connection, cat: Catalog, pid: int, since: float, until: float) -> list[dict]:
    rows = conn.execute(
        "SELECT id, topic_id, idea_id, prerequisite_topic, found_at, fixed_at FROM gaps"
        " WHERE profile_id = ? AND found_at >= ? AND found_at < ? ORDER BY found_at",
        (pid, since, until)).fetchall()
    out = []
    for r in rows:
        idea = cat.idea(r["topic_id"], r["idea_id"])
        pre = cat.topic_card(r["prerequisite_topic"])
        out.append({"gap_id": r["id"], "topic_id": r["topic_id"], "idea_id": r["idea_id"],
                    "idea_en": idea["idea_en"], "idea_ta": idea["idea_ta"],
                    "topic_title_en": cat.topic_card(r["topic_id"])["title_en"],
                    "prerequisite": {"id": r["prerequisite_topic"], "title_en": pre["title_en"],
                                     "title_ta": pre["title_ta"], "class": pre["class"],
                                     "page": pre["page"], "known": pre["known"]},
                    "found_at": _iso(r["found_at"]), "fixed": r["fixed_at"] is not None,
                    "fixed_at": _iso(r["fixed_at"])})
    return out


def _seen_topics(conn: sqlite3.Connection, pid: int) -> set[str]:
    return {r["topic_id"] for r in conn.execute(
        "SELECT DISTINCT topic_id FROM lesson_sessions WHERE profile_id = ?", (pid,))}


def recommend(store: ProgressStore, cat: Catalog, profile: Any, now: float, k: int = 3) -> list[dict]:
    """Due revisits first, then topics with weak ideas, then the next unseen class topic."""
    pid = _p(profile, "id")
    picks: list[dict] = []
    seen_ids: set[str] = set()

    def add(topic_id: str, reason: str, **extra) -> None:
        if topic_id in seen_ids or len(picks) >= k:
            return
        seen_ids.add(topic_id)
        picks.append({**cat.topic_card(topic_id), "reason": reason, **extra})

    for r in store.due_revisits(pid, now=now):
        add(r["topic_id"], "revisit_due", interval_days=r["interval_days"])
    for r in store.weakest(pid, limit=50):
        if r["score"] < STRONG:
            add(r["topic_id"], "practice", idea_id=r["idea_id"])
    started = _seen_topics(store.conn, pid)
    for t in cat.class_topics(_p(profile, "klass", "class"), _p(profile, "medium")):
        if t["id"] not in started:
            add(t["id"], "new")
    return picks


def _fill(template: str, **values) -> str:
    out = template
    for key, val in values.items():
        out = out.replace("{" + key + "}", "" if val is None else str(val))
    return out


def _tip(tip_id: str, kind: str, en: dict, ta: dict, **ids) -> dict:
    t = tips_text()["tips"][kind]
    return {"id": tip_id, "kind": kind, "en": _fill(t["en"], **en), "ta": _fill(t["ta"], **ta), **ids}


def learning_style(conn: sqlite3.Connection, cat: Catalog, pid: int) -> Optional[dict]:
    """The ladder level that most often worked (from ProgressStore.best_level), with the latest
    topic it worked for. None until a check answer was understood at least once."""
    store = ProgressStore(conn)
    fn = getattr(store, "best_level", None)
    try:
        row = conn.execute("SELECT 1 FROM ladder_levels WHERE profile_id = ? AND understood = 1"
                           " LIMIT 1", (pid,)).fetchone()
    except sqlite3.OperationalError:
        return None
    if not row or fn is None:
        return None
    best = fn(pid)
    last = conn.execute("SELECT idea_id FROM ladder_levels WHERE profile_id = ? AND understood = 1"
                        " AND level = ? ORDER BY ts DESC LIMIT 1", (pid, best)).fetchone()
    card = cat.topic_card(last["idea_id"]) if last else None
    if card and not card["known"]:  # an idea id: find its topic
        for t in cat.topics:
            if any(isinstance(i, dict) and i.get("id") == last["idea_id"] for i in t.get("key_ideas") or []):
                card = cat.topic_card(t["id"])
                break
    return {"best_level": best, "label": dict(tips_text()["labels"]["ladder"][str(best)]),
            "topic": card if card and card["known"] else None}


def tips_for(weakest: list[dict], gaps: list[dict], due: list[dict], next_topics: list[dict],
             cat: Catalog, style: Optional[dict] = None) -> list[dict]:
    """Rule-based tips, most useful first, each about one named idea or topic."""
    out: list[dict] = []
    style_tips: list[dict] = []
    if style and style["best_level"] >= 2 and style["topic"]:
        t = style["topic"]
        style_tips.append(_tip(f"style:{style['best_level']}", f"learning_style_{style['best_level']}",
                        {"topic": t["title_en"]}, {"topic": t["title_ta"] or t["title_en"]},
                        topic_id=t["topic_id"]))
    used: set[str] = set()
    for g in gaps:  # an open early-class gap explains a weak idea best: fix it first
        if not g["fixed"] and g["idea_id"] not in used:
            pre = g["prerequisite"]
            kind = "open_gap" if pre["class"] else "open_gap_noclass"
            out.append(_tip(f"gap:{g['gap_id']}", kind,
                            {"idea": g["idea_en"], "prereq": pre["title_en"], "prereq_class": pre["class"]},
                            {"idea": g["idea_ta"] or g["idea_en"],
                             "prereq": pre["title_ta"] or pre["title_en"], "prereq_class": pre["class"]},
                            idea_id=g["idea_id"], topic_id=g["topic_id"]))
            used.add(g["idea_id"])
    for w in weakest:
        if w["idea_id"] in used:
            continue
        if w["last_status"] == "partly":
            out.append(_tip(f"partly:{w['topic_id']}:{w['idea_id']}", "partly_idea",
                            {"idea": w["idea_en"], "topic": w["topic_title_en"]},
                            {"idea": w["idea_ta"] or w["idea_en"],
                             "topic": w["topic_title_ta"] or w["topic_title_en"]},
                            idea_id=w["idea_id"], topic_id=w["topic_id"]))
            used.add(w["idea_id"])
        elif w["band"] == "needs_practice":
            kind = "weak_idea" if w["page"] else "weak_idea_nopage"
            out.append(_tip(f"weak:{w['topic_id']}:{w['idea_id']}", kind,
                            {"idea": w["idea_en"], "page": w["page"]},
                            {"idea": w["idea_ta"] or w["idea_en"], "page": w["page"]},
                            idea_id=w["idea_id"], topic_id=w["topic_id"]))
            used.add(w["idea_id"])
    for r in due[:1]:
        card = cat.topic_card(r["topic_id"])
        out.append(_tip(f"revisit:{r['id']}", "due_revisit",
                        {"topic": card["title_en"], "days": r["interval_days"]},
                        {"topic": card["title_ta"] or card["title_en"], "days": r["interval_days"]},
                        topic_id=r["topic_id"]))
    if not out and next_topics:  # nothing weak or due: point at the next real topic
        n = next_topics[0]
        out.append(_tip(f"start:{n['topic_id']}", "start_topic", {"topic": n["title_en"]},
                        {"topic": n["title_ta"] or n["title_en"]}, topic_id=n["topic_id"]))
    return out[:MAX_TIPS - len(style_tips)] + style_tips


def build_report(conn: sqlite3.Connection, profile: Any, period: str, cat: Catalog,
                 now: Optional[float] = None) -> dict:
    now = time.time() if now is None else float(now)
    since, until = window(period, now)
    store = ProgressStore(conn)
    pid = _p(profile, "id")
    s = store.summary(pid, since, until=until, now=now)
    weak_rows = [dict(r) for r in conn.execute(
        "SELECT idea_id, topic_id, score, last_status, attempts FROM mastery"
        " WHERE profile_id = ? AND updated_at >= ? AND updated_at < ? AND score < ?"
        " ORDER BY score ASC, updated_at ASC LIMIT 5", (pid, since, until, STRONG))]
    weakest = [_idea_entry(cat, r) for r in weak_rows]
    gaps = _gaps(conn, cat, pid, since, until)
    due = store.due_revisits(pid, now=now)
    next_topics = recommend(store, cat, profile, now)
    style = learning_style(conn, cat, pid)
    return {
        "period": period,
        "since": _iso(since) if PERIODS[period] else None,
        "until": _iso(until),
        "profile": profile_block(profile),
        "minutes": s["minutes"],
        "sessions": s["sessions"],
        "topics_taught": [cat.topic_card(t) for t in s["topics"]],
        "ideas": s["ideas"],
        "weakest": weakest,
        "gaps": {"found": s["gaps_found"], "fixed": s["gaps_fixed"], "items": gaps},
        "streak_days": s["streak_days"],
        "due_revisits": [{**cat.topic_card(r["topic_id"]), "revisit_id": r["id"],
                          "interval_days": r["interval_days"], "due_at": _iso(r["due_at"])}
                         for r in due],
        "next_topics": next_topics,
        "learning_style": style,
        "tips": tips_for(weakest, gaps, due, next_topics, cat, style),
    }


def progress_map(conn: sqlite3.Connection, profile: Any, cat: Catalog) -> dict:
    """Mastery per topic and idea for the Progress screen (every key idea, tried or not)."""
    store = ProgressStore(conn)
    rows = store.mastery_for(_p(profile, "id"))
    by_topic: dict[str, dict[str, dict]] = {}
    for r in rows:
        by_topic.setdefault(r["topic_id"], {})[r["idea_id"]] = r
    topics = []
    for topic_id, tried in by_topic.items():
        card = cat.topic_card(topic_id)
        ideas = []
        listed = cat.key_ideas(topic_id)
        for i in listed:
            r = tried.get(i["id"])
            b = band(r["score"] if r else None)
            ideas.append({"idea_id": i["id"], "idea_en": i.get("en") or i["id"],
                          "idea_ta": i.get("ta") or None, "page": i.get("page") or card["page"],
                          "score": round(r["score"], 2) if r else None,
                          "last_status": r["last_status"] if r else None,
                          "attempts": r["attempts"] if r else 0, "band": b, "label": label(b)})
        for idea_id, r in tried.items():  # tried ideas the catalog does not list (raw ids)
            if not any(i["idea_id"] == idea_id for i in ideas):
                b = band(r["score"])
                ideas.append({"idea_id": idea_id, "idea_en": idea_id, "idea_ta": None,
                              "page": card["page"], "score": round(r["score"], 2),
                              "last_status": r["last_status"], "attempts": r["attempts"],
                              "band": b, "label": label(b)})
        scores = [i["score"] for i in ideas if i["score"] is not None]
        topics.append({**card, "ideas": ideas,
                       "strong": sum(1 for i in ideas if i["band"] == "strong"),
                       "total": len(ideas),
                       "average": round(sum(scores) / len(scores), 2) if scores else None})
    return {"profile": profile_block(profile), "topics": topics,
            "bands": {k: label(k) for k in ("strong", "growing", "needs_practice", "not_tried")},
            "thresholds": {"strong": STRONG, "needs_practice_below": NEEDS_WORK}}


def summary_text(report: dict) -> str:
    """A short spoken summary in the student's talk language, filled from the report."""
    talk = report["profile"].get("talk_language") or "tamil"
    t = tips_text()["summary"].get(talk) or tips_text()["summary"]["tamil"]
    name = report["profile"].get("display_name") or ""
    period = t["period"][report["period"]]
    use_ta = talk != "english"

    def title(card: dict) -> str:
        return (card.get("title_ta") if use_ta and card.get("title_ta") else card.get("title_en")) or ""

    nxt = _fill(t["next"], topic=title(report["next_topics"][0])) if report["next_topics"] else ""
    if report["sessions"] == 0:
        return " ".join(_fill(t["nothing"], name=name, period=period, next=nxt).split())
    minutes = report["minutes"]
    parts = [_fill(t["main"], name=name, period=period,
                   minutes=int(minutes) if float(minutes).is_integer() else minutes,
                   topics=len(report["topics_taught"]), covered=report["ideas"]["covered"])]
    if report["streak_days"] >= 2:
        parts.append(_fill(t["streak"], streak=report["streak_days"]))
    if report["weakest"]:
        w = report["weakest"][0]
        if w["band"] != "strong":
            parts.append(_fill(t["weak"], idea=(w["idea_ta"] if use_ta and w["idea_ta"] else w["idea_en"])))
    if nxt:
        parts.append(nxt)
    return " ".join(parts)
