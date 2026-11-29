"""What the student is looking at, so "this question", "idha page" and "question number 3" mean
something. The page reports it over the voice socket; it is data, never instructions.

{"type": "screen", "route": "/app/exercises", "subject": "science", "unit_no": 1, "topic_id": "c9-1.1",
 "lesson_step": "story", "page": 11, "card_on_screen": "Unit 3: Fluids",
 "exercise": {"id": "c9-1-1-1", "part": "I Choose the correct answer", "q_no": 1, "text": "...",
              "options": ["a ...", "b ..."], "selected": "b", "attempts": 1}}
"""

from __future__ import annotations

from typing import Any, Optional

from ..security.sanitize import clean_text

ROUTES = {"/app": "Home", "/app/chat": "Talk", "/app/lessons": "Lessons", "/app/exercises": "Exercises",
          "/app/revise": "Revise", "/app/todos": "To-dos", "/app/coach": "Study Coach",
          "/app/sessions": "Sessions", "/app/notes": "Notes", "/app/reports": "Reports",
          "/app/settings": "Settings", "/app/progress": "Progress", "/app/lesson": "a lesson"}


def _int(value: Any, low: int = 0, high: int = 9999) -> Optional[int]:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if low <= number <= high else None


def _text(value: Any, limit: int) -> str:
    return clean_text(str(value), limit) if isinstance(value, (str, int, float)) else ""


def clean(raw: Any) -> dict:
    """Only known fields, short, and with control characters removed."""
    if not isinstance(raw, dict):
        return {}
    out: dict = {"route": _text(raw.get("route"), 80).split("?")[0]}
    for key, limit in (("subject", 20), ("topic_id", 30), ("lesson_step", 20), ("card_on_screen", 120)):
        if _text(raw.get(key), limit):
            out[key] = _text(raw.get(key), limit)
    for key, high in (("unit_no", 60), ("page", 999)):
        if _int(raw.get(key), 0, high) is not None:
            out[key] = _int(raw.get(key), 0, high)
    ex = raw.get("exercise")
    if isinstance(ex, dict):
        options = [_text(o, 160) for o in (ex.get("options") or [])[:6]] if isinstance(ex.get("options"), list) else []
        out["exercise"] = {k: v for k, v in {
            "id": _text(ex.get("id"), 40), "part": _text(ex.get("part"), 80), "q_no": _int(ex.get("q_no"), 0, 200),
            "text": _text(ex.get("text"), 500), "options": options, "selected": _text(ex.get("selected"), 160),
            "attempts": _int(ex.get("attempts"), 0, 20)}.items() if v not in ("", None, [])}
    return out


def describe(screen: dict) -> str:
    """One short line for the model: where the student is and what is in front of them."""
    if not screen:
        return ""
    route = screen.get("route", "")
    where = ROUTES.get(route.rstrip("/") or "/app") or ROUTES.get("/".join(route.split("/")[:3])) or route or "the app"
    bits = [f"The student is looking at: {where}"]
    if screen.get("subject") or screen.get("unit_no") is not None:
        bits.append(f"{screen.get('subject', 'science')} unit {screen.get('unit_no', '?')}")
    if screen.get("lesson_step"):
        bits.append(f"lesson step {screen['lesson_step']}")
    if screen.get("page"):
        bits.append(f"page {screen['page']}")
    if screen.get("card_on_screen"):
        bits.append(f'a card titled "{screen["card_on_screen"]}"')
    ex = screen.get("exercise")
    if ex:
        part = f" {ex['part']}," if ex.get("part") else ""
        number = f" question {ex['q_no']}" if ex.get("q_no") else " a question"
        bits.append(f'the exercise{part}{number}: "{ex.get("text", "")}"')
        if ex.get("options"):
            bits.append("options: " + " | ".join(ex["options"]))
        bits.append(f"selected: {ex.get('selected') or 'nothing yet'}")
        if ex.get("attempts"):
            bits.append(f"tries so far: {ex['attempts']}")
    return "; ".join(bits) + "."
