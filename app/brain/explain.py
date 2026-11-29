"""Port to the explanation ladder (app/explain/).

    ladder = Ladder(profile, retriever=None, llm=None, progress=None)
    ladder.start(question) / ladder.start(idea=(topic_id, idea_id))   -> Explanation, level 1
    ladder.simpler()                                                   -> one level down (2, 3, 4)
    ladder.level, ladder.reset()

Explanation: level, level_name, sentences, steps [{index, sentences, check, about}], citations
[{page, chunk_id, topic_id}], check_question, honest_refusal, refusal (distress, personal,
unsafe, cheating), nearest_topic, verified. Fields are read with getattr so a pydantic model, a
plain object or a dict all work. Until app/explain lands on main the lesson runs without it and
falls back to its own lines (re-ask, mini-story, the prerequisite pack's story).
"""

from __future__ import annotations

from typing import Any, Callable, Optional


def field(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def dump(obj: Any) -> Any:
    if hasattr(obj, "model_dump"):
        return obj.model_dump()
    if isinstance(obj, dict):
        return obj
    if obj is None:
        return None
    return {k: v for k, v in vars(obj).items() if not k.startswith("_")}


def event_fields(exp: Any) -> dict:
    """What the UI needs: the level (for the "Simpler please" button), the sentences, and the
    page citations (for the "See page N" chip)."""
    citations = [dump(c) for c in field(exp, "citations", []) or []]
    pages = sorted({c.get("page") for c in citations if isinstance(c, dict) and c.get("page")})
    steps = [{"index": field(s, "index"), "sentences": list(field(s, "sentences", []) or []),
              "check": field(s, "check"), "about": field(s, "about")}
             for s in field(exp, "steps", []) or []]
    return {"level": field(exp, "level"), "level_name": field(exp, "level_name"),
            "sentences": list(field(exp, "sentences", []) or []), "steps": steps,
            "citations": citations, "pages": pages,
            "check_question": field(exp, "check_question"),
            "honest_refusal": bool(field(exp, "honest_refusal", False)),
            "refusal": field(exp, "refusal"), "nearest_topic": dump(field(exp, "nearest_topic")),
            "verified": bool(field(exp, "verified", True)), "can_simplify": (field(exp, "level") or 4) < 4}


def default_factory(progress=None) -> Optional[Callable[[dict], Any]]:
    """A Ladder maker when app/explain is installed, else None."""
    try:
        from .. import explain  # type: ignore[attr-defined]

        ladder_cls = getattr(explain, "Ladder")
    except (ImportError, AttributeError):
        return None

    def make(profile: dict) -> Any:
        return ladder_cls(profile, progress=progress)

    return make
