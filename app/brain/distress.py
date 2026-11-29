"""Distress check: the phrase list in data/distress.json (data, reviewed by people), matched
fuzzily on whole phrases. The LLM's typed `distress` flag is the other half of the hybrid."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from rapidfuzz import fuzz

from ..config import ROOT

DEFAULT_PATH = ROOT / "data" / "distress.json"
HELPLINE = {"name": "Tele-MANAS", "number": "14416"}
MATCH = 90


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w஀-௿ ]", " ", text.lower())).strip()


@lru_cache(maxsize=4)
def load(path: str = str(DEFAULT_PATH)) -> tuple[tuple[str, ...], dict]:
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return (), dict(HELPLINE)
    phrases = tuple(_norm(p) for p in raw.get("phrases", []) if isinstance(p, str) and p.strip())
    return phrases, dict(raw.get("helpline") or HELPLINE)


def is_distress(text: str, path: str = str(DEFAULT_PATH)) -> bool:
    phrases, _ = load(path)
    t = _norm(text)
    if not t:
        return False
    for p in phrases:
        if len(p) < 5:
            continue
        if p in t:
            return True
        if len(t) >= len(p) and fuzz.partial_ratio(p, t) >= MATCH:
            return True
    return False


def helpline(path: str = str(DEFAULT_PATH)) -> dict:
    return load(path)[1]
