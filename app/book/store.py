"""Runtime access to the committed book data: topic index, packs, topic search.

The Pack loader reads one confirmed topic's pack into memory (no retrieval happens there);
`find_topics` turns free speech ("elai food make pannuradhu") into the 3 closest topic cards
using the hybrid index, aggregated per section.
"""

from __future__ import annotations

import json
import threading
from functools import lru_cache
from pathlib import Path
from typing import Optional

from rapidfuzz import fuzz

from ..config import ROOT
from .index import BookIndex

DATA_DIR = ROOT / "data"


class PackNotFound(KeyError):
    pass


class BookStore:
    def __init__(self, data_dir: Path = DATA_DIR):
        self.data_dir = Path(data_dir)
        self._lock = threading.Lock()
        self._packs: dict[str, dict] = {}
        path = self.data_dir / "topics.json"
        raw = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"topics": []}
        self.index_doc = raw
        self.topics: list[dict] = raw.get("topics", [])
        others = [{**o, "section_id": o.get("section_id", o["id"]), "teachable": False}
                  for o in raw.get("other_packs", [])]
        self.by_id = {t["id"]: t for t in self.topics + others}
        self.by_section = {t["section_id"]: t for t in self.topics + others if t.get("section_id")}

    def card(self, topic: dict) -> dict:
        return {k: topic.get(k) for k in ("id", "title_en", "title_ta", "class", "term", "medium",
                                           "chapter", "chapter_title", "page", "section_id")}

    def pack(self, topic_id: str) -> dict:
        """Load a topic's full pack once and keep it in memory."""
        with self._lock:
            if topic_id in self._packs:
                return self._packs[topic_id]
            topic = self.by_id.get(topic_id)
            if topic is None:
                raise PackNotFound(topic_id)
            pack = json.loads((self.data_dir / topic["pack"]).read_text(encoding="utf-8"))
            self._packs[topic_id] = pack
            return pack

    def topic_for_chunk(self, chunk: dict) -> Optional[dict]:
        t = self.by_section.get(chunk["section_id"])
        if t is None:  # sub-sections roll up to their parent section's topic
            for sid, topic in self.by_section.items():
                if chunk["section_id"].startswith(sid):
                    return topic
        return t

    def find_topics(self, index, speech: str, k: int = 3, klass: Optional[int] = None) -> list[dict]:
        scores: dict[str, float] = {}
        if index is not None:
            for h in index.hybrid(speech, k=20, pool=40, klass=klass):
                t = self.topic_for_chunk(index.chunk(h.chunk_id))
                if t:
                    scores[t["id"]] = scores.get(t["id"], 0.0) + h.score
        # Title match helps "photosynthesis puriyala" style requests.
        low = speech.lower()
        for t in self.topics:
            if klass is not None and t.get("class") != klass:
                continue
            title = max(fuzz.partial_ratio(t["title_en"].lower(), low),
                        fuzz.partial_ratio(t.get("title_ta", ""), speech) if t.get("title_ta") else 0)
            if title >= 85 and len(low) >= 4:
                scores[t["id"]] = scores.get(t["id"], 0.0) + 0.05 * (title / 100)
        ranked = sorted(scores, key=lambda tid: -scores[tid])[:k]
        return [{**self.card(self.by_id[tid]), "score": round(scores[tid], 4)} for tid in ranked]


@lru_cache(maxsize=2)
def get_store(data_dir: str = str(DATA_DIR)) -> BookStore:
    return BookStore(Path(data_dir))
