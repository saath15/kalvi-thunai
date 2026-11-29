"""Read-only lookup of real topic titles, pages and key ideas from data/topics.json and data/packs.

Reports never invent a title: anything not found here is shown by its raw id with `known: false`.
Packs are indexed by id and by section_id, so a prerequisite stored as a lower-class section id
(for example a Class 6 section) still gets its real title when that book's pack exists.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Optional

_lock = threading.Lock()
_cache: dict[str, tuple[float, "Catalog"]] = {}


def _read(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


class Catalog:
    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        raw = _read(self.data_dir / "topics.json")
        topics = raw.get("topics", []) if isinstance(raw, dict) else (raw or [])
        self.topics: list[dict] = [t for t in topics if isinstance(t, dict) and t.get("id")]
        self._by_key: dict[str, dict] = {}
        packs_dir = self.data_dir / "packs"
        if packs_dir.is_dir():
            for p in sorted(packs_dir.glob("*.json")):
                pack = _read(p)
                if isinstance(pack, dict) and pack.get("id") and pack.get("title_en"):
                    self._index(pack)
        for t in self.topics:  # topics.json wins over a pack with the same id
            self._index(t)

    def _index(self, entry: dict) -> None:
        self._by_key[str(entry["id"])] = entry
        if entry.get("section_id"):
            self._by_key.setdefault(str(entry["section_id"]), entry)

    def topic(self, topic_id: Optional[str]) -> Optional[dict]:
        return self._by_key.get(str(topic_id)) if topic_id is not None else None

    def topic_card(self, topic_id: str) -> dict:
        """Title, class and printed page of a topic, or an honest placeholder."""
        t = self.topic(topic_id)
        if t is None:
            return {"topic_id": topic_id, "title_en": topic_id, "title_ta": None, "class": None,
                    "chapter": None, "page": None, "known": False}
        return {"topic_id": topic_id, "title_en": t.get("title_en") or topic_id,
                "title_ta": t.get("title_ta") or None, "class": t.get("class"),
                "chapter": t.get("chapter"), "page": t.get("page"), "known": True}

    def idea(self, topic_id: str, idea_id: str) -> dict:
        t = self.topic(topic_id)
        for i in (t or {}).get("key_ideas") or []:
            if isinstance(i, dict) and i.get("id") == idea_id:
                return {"idea_id": idea_id, "idea_en": i.get("en") or idea_id,
                        "idea_ta": i.get("ta") or None,
                        "page": i.get("page") or (t or {}).get("page"), "known": True}
        return {"idea_id": idea_id, "idea_en": idea_id, "idea_ta": None,
                "page": (t or {}).get("page"), "known": False}

    def key_ideas(self, topic_id: str) -> list[dict]:
        t = self.topic(topic_id)
        return [i for i in (t or {}).get("key_ideas") or [] if isinstance(i, dict) and i.get("id")]

    def class_topics(self, klass: int, medium: Optional[str]) -> list[dict]:
        """Teachable topics for a class (and medium when the file says one), in book order."""
        want = norm_medium(medium)
        return [t for t in self.topics if t.get("class") == klass
                and (not want or not t.get("medium") or norm_medium(t.get("medium")) == want)]


def norm_medium(value: Optional[str]) -> Optional[str]:
    """Packs say "ta"/"en"; profiles say "tamil"/"english"."""
    v = (value or "").strip().lower()
    return {"ta": "tamil", "en": "english"}.get(v, v) or None


def get_catalog(data_dir: Path) -> Catalog:
    """One catalog per data dir, rebuilt when topics.json changes."""
    data_dir = Path(data_dir)
    path = data_dir / "topics.json"
    try:
        stamp = path.stat().st_mtime
    except OSError:
        stamp = 0.0
    packs = data_dir / "packs"
    try:
        stamp += packs.stat().st_mtime if packs.is_dir() else 0.0
    except OSError:
        pass
    key = str(data_dir.resolve())
    with _lock:
        hit = _cache.get(key)
        if hit and hit[0] == stamp:
            return hit[1]
        cat = Catalog(data_dir)
        _cache[key] = (stamp, cat)
        return cat
