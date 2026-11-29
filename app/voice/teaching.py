"""Learning by talking: the student teaches the assistant, and it works out what they understood.

start_teaching   the student says they will explain it now (their words are checked). The book's key
                 points for the open topic are handed to the voice, which then listens.
finish_teaching  they are done: the voice says which points they covered, partly covered or missed,
                 quoting them. A quote that is not in what they actually said is not accepted. The
                 result is saved to their progress and answered in the same talk.
Topics without a book pack still work: the voice compares with the book text it opened.
"""

from __future__ import annotations

import logging
from typing import Any, Optional

from rapidfuzz import fuzz

log = logging.getLogger("kt.teaching")
MAX_POINTS = 10
QUOTE_MATCH = 75  # how closely a quote must match the student's own words

LISTEN = ("Now you are the student and they are the teacher. Say one very short line inviting them to start, "
          "then listen. While they pause, answer with only a tiny sound or two words in their language (\"mm\", "
          "\"sari, aprom?\"). Do not correct, explain or finish their sentences. When they say they are done, "
          "or ask how they did, call finish_teaching with what you understood from THEIR words.")
AFTER = ("Answer them now in their language, in a few spoken sentences: first what they got right, using "
         "their own words; then the ONE most important thing missing or mistaken, as a gentle question. If "
         "they cannot answer it, explain that one point simply from the book and ask them to say it back. "
         "Never give marks or a score.")


def _plain(text: str) -> str:
    return " ".join("".join(c if c.isalnum() else " " for c in str(text).casefold()).split())


def said_it(quote: str, words: str) -> bool:
    wanted, said = _plain(quote), _plain(words)
    return len(wanted) >= 3 and bool(said) and (wanted in said or fuzz.partial_ratio(wanted, said) >= QUOTE_MATCH)


def book_points(packs: list[dict], section: str = "") -> list[dict]:
    """Key ideas of the open section (or unit) as comparison points: [{id, point, page, topic}]."""
    chosen = [p for p in packs if section and str(p.get("section_no", "")) == section] or packs
    out = []
    for pack in chosen:
        for idea in pack.get("key_ideas", []):
            if idea.get("id") and idea.get("en"):
                out.append({"id": str(idea["id"]), "point": str(idea["en"]), "page": idea.get("page"),
                            "topic": str(pack.get("id", ""))})
    return out[:MAX_POINTS]


def parse_lines(value: Any) -> list[tuple[str, str]]:
    """"id or point :: their words" per line -> [(key, quote)]."""
    out = []
    for line in str(value or "").splitlines():
        key, _, quote = line.partition("::")
        key = key.strip().strip("-• ").strip()
        if key:
            out.append((key[:200], quote.strip().strip('"“”')[:300]))
    return out[:MAX_POINTS * 2]


def judge(points: list[dict], words: str, covered: Any, partly: Any, missing: Any) -> list[dict]:
    """Each book point's status from the voice's report, trusting only quotes they really said."""
    by_key = {p["id"].casefold(): p for p in points}
    for p in points:
        by_key.setdefault(_plain(p["point"])[:60], p)

    def find(key: str) -> Optional[dict]:
        hit = by_key.get(key.casefold())
        if hit is not None:
            return hit
        best = max(points, key=lambda p: fuzz.token_set_ratio(_plain(key), _plain(p["point"])), default=None)
        return best if best and fuzz.token_set_ratio(_plain(key), _plain(best["point"])) >= 70 else None

    result: dict[str, dict] = {}
    for status, report in (("covered", covered), ("partly", partly), ("missing", missing)):
        for key, quote in parse_lines(report):
            point = find(key)
            if point is None or point["id"] in result:
                continue
            real = quote if quote and said_it(quote, words) else ""
            final = status
            if status in ("covered", "partly") and not real:
                final = "missing" if status == "partly" else "partly"  # claimed without their words
            result[point["id"]] = {**point, "status": final, "evidence": real}
    for point in points:  # not mentioned in the report at all: not explained
        result.setdefault(point["id"], {**point, "status": "missing", "evidence": ""})
    return [result[p["id"]] for p in points]


ASSESS = (
    "A school student has just explained a topic aloud, in Tamil, Tanglish, English or another language. "
    "For EACH book point decide, from their words only, whether they explained it: covered (the idea is there, "
    "in any wording or language), partly (touched, incomplete or muddled) or missing. For covered and partly, "
    "quote the exact words they used, copied character for character from STUDENT WORDS. List anything they "
    'said that is wrong. Reply JSON only: {"points": [{"id": "...", "status": "covered|partly|missing", '
    '"quote": "..."}], "mistakes": "..."}')


def assess(points: list[dict], words: str, complete: Any = None) -> Optional[tuple[list[dict], str]]:
    """The text model reads what they said against the book points: (judged points, mistakes), or None
    when it cannot (the voice's own report is used then). Blocking."""
    from ..book import llm
    from ..security.policy import build_messages

    ask = complete or llm.complete
    data = {"BOOK POINTS": chr(10).join(f"{p['id']}: {p['point']}" for p in points), "STUDENT WORDS": words[:4000]}
    try:
        res = ask(build_messages(ASSESS, data, "Judge now."), json_mode=True, max_tokens=900,
                  temperature=0.0, timeout=12.0)
        got = llm.parse_json(res.text)
        rows = {str(r.get("id")): r for r in got["points"] if isinstance(r, dict)}
        if not any(p["id"] in rows for p in points):
            return None
    except Exception as exc:  # noqa: BLE001 - the voice's report stands in
        log.warning("teach-back not assessed: %s: %s", type(exc).__name__, str(exc)[:160])
        return None
    report = {"covered": [], "partly": [], "missing": []}
    for p in points:
        row = rows.get(p["id"], {})
        status = row.get("status") if row.get("status") in report else "missing"
        report[status].append(f"{p['id']} :: {' '.join(str(row.get('quote') or '').split())}")
    judged = judge(points, words, *(chr(10).join(report[k]) for k in ("covered", "partly", "missing")))
    return judged, str(got.get("mistakes") or "")[:600]


def save(conn: Any, profile_id: int, judged: list[dict]) -> int:
    """Write the judged points to progress, one session per topic. Returns how many were saved."""
    from ..progress.store import ProgressStore

    store = ProgressStore(conn)
    saved = 0
    for topic in dict.fromkeys(j["topic"] for j in judged if j.get("topic")):
        session = store.start_session(profile_id, topic, "lesson")
        for j in (x for x in judged if x["topic"] == topic):
            store.record_idea(session, j["id"], j["status"], j["evidence"] or None)
            saved += 1
        store.end_session(session)
        store.schedule_revisits(profile_id, topic)  # asked again in 3, 7 and 21 days
    conn.commit()
    return saved
