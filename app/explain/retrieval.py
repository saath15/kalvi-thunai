"""Book grounding for the ladder: an adapter over the app/book retrieval API (read-only use).

The Retriever protocol is what the Ladder needs; BookRetriever implements it with the hybrid
index (app/book/index), the confidence rule of app/book/doubt.is_confident, and the topic
catalog (data/topics.json + data/packs) for ideas, probes and prerequisites. Tests pass a fake.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Protocol

from ..config import ROOT
from ..reports.catalog import get_catalog, norm_medium
from .types import Source, TopicRef


class Retriever(Protocol):
    def search(self, query: str, *, klass: Optional[int], medium: Optional[str],
               k: int = 4) -> tuple[list[Source], bool]: ...
    def topic(self, topic_id: str) -> Optional[dict]: ...
    def topic_for(self, source: Source) -> Optional[dict]: ...
    def idea_sources(self, topic_id: str, idea_id: Optional[str] = None) -> list[Source]: ...


def topic_ref(t: Optional[dict]) -> Optional[TopicRef]:
    if not t:
        return None
    return TopicRef(topic_id=str(t.get("id")), title_en=t.get("title_en"),
                    title_ta=t.get("title_ta"), klass=t.get("class"), page=t.get("page"))


def prerequisite_ids(topic: dict) -> list[str]:
    out = []
    for p in topic.get("prerequisites") or []:
        sid = p.get("section_id") if isinstance(p, dict) else p
        if sid:
            out.append(str(sid))
    return out


def probe_for(topic: Optional[dict], idea_id: Optional[str]) -> Optional[str]:
    for i in (topic or {}).get("key_ideas") or []:
        if isinstance(i, dict) and (idea_id is None or i.get("id") == idea_id) and i.get("probe_ta"):
            return i["probe_ta"]
    for p in (topic or {}).get("probes") or []:
        if isinstance(p, dict) and (idea_id is None or p.get("idea_id") == idea_id) and p.get("ta"):
            return p["ta"]
    return None


class BookRetriever:
    def __init__(self, data_dir: Path = ROOT / "data") -> None:
        self.data_dir = Path(data_dir)
        self._index = None
        self._loaded = False

    # ---- index --------------------------------------------------------------------------
    def _idx(self):
        if not self._loaded:
            self._loaded = True
            from ..book import index as bi
            try:
                self._index = bi.get_retriever(self.data_dir)
            except Exception:  # noqa: BLE001 - no index means honest "not in the book"
                self._index = None
        return self._index

    def search(self, query, *, klass, medium, k=6):
        """Top chunks plus the book's own in-book gate (app.book.doubt.in_book)."""
        idx = self._idx()
        if idx is None or not query.strip():
            return [], False
        from ..book.doubt import in_book
        one = {"tamil": "ta", "english": "en"}.get(norm_medium(medium) or "", None)
        med = [one, "both"] if one else None  # the English and Tamil language books are medium "both"
        classes = [klass] if klass is not None else None
        try:
            gate = in_book(idx, query, classes=classes, medium=med, k=k)
            if not gate["hits"] and med:  # e.g. Tamil medium but only English packs indexed
                gate = in_book(idx, query, classes=classes, medium=None, k=k)
        except Exception:  # noqa: BLE001 - a broken index means honest "not in the book"
            return [], False
        out = []
        for h in gate["hits"][:k]:
            topic = self._topic_for_chunk(h)
            out.append(Source(id=h["chunk_id"], text=h["text"], page=h.get("printed_page"),
                              topic_id=topic.get("id") if topic else h.get("section_id"),
                              klass=h.get("class"), medium=h.get("medium")))
        return out, bool(gate.get("in_book"))

    # ---- catalog ------------------------------------------------------------------------
    def _cat(self):
        return get_catalog(self.data_dir)

    def topic(self, topic_id):
        return self._cat().topic(topic_id)

    def _topic_for_chunk(self, chunk: dict) -> Optional[dict]:
        sid = chunk.get("section_id")
        cat = self._cat()
        t = cat.topic(sid) if sid else None
        if t is None and sid:  # sub-sections roll up to their parent section's topic
            parts = str(sid).split(".")
            while len(parts) > 1 and t is None:
                parts = parts[:-1]
                t = cat.topic(".".join(parts))
        return t

    def topic_for(self, source):
        if source.topic_id:
            return self.topic(source.topic_id)
        idx = self._idx()
        try:
            return self._topic_for_chunk(idx.chunk(source.id)) if idx else None
        except KeyError:
            return None

    def idea_sources(self, topic_id, idea_id=None):
        topic = self.topic(topic_id)
        if not topic:
            return []
        idx = self._idx()
        out: list[Source] = []
        seen: set[str] = set()
        for i in topic.get("key_ideas") or []:
            if not isinstance(i, dict) or (idea_id and i.get("id") != idea_id):
                continue
            text = " ".join(x for x in (i.get("en"), i.get("evidence")) if x)
            out.append(Source(id=f"{topic_id}#{i.get('id')}", text=text,
                              page=i.get("page") or topic.get("page"), topic_id=topic_id,
                              klass=topic.get("class"), medium=topic.get("medium")))
            cid = i.get("chunk_id")
            if idx is not None and cid and cid not in seen:
                try:
                    c = idx.chunk(cid)
                except KeyError:
                    c = None
                if c:
                    seen.add(cid)
                    out.append(Source(id=cid, text=c["text"], page=c.get("printed_page"),
                                      topic_id=topic_id, klass=c.get("class"),
                                      medium=c.get("medium")))
        return out
