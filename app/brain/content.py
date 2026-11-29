"""Topic packs as the lesson sees them.

Everything here comes from the committed book data (data/topics.json and data/packs/, built by
the book pipeline from the Tamil Nadu state board textbooks). This module never supplies lesson
content of its own: no ideas, pages or stories are made up here.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from ..book.store import BookStore, PackNotFound

MEDIUM_CODE = {"tamil": "ta", "english": "en"}
STORY_FALLBACK_IDEAS = 3


@dataclass(frozen=True)
class Idea:
    id: str
    en: str
    ta: str
    probe_ta: str
    terms: tuple[str, ...]
    page: Optional[int] = None
    chunk_id: Optional[str] = None


@dataclass
class Topic:
    id: str
    title_en: str
    title_ta: str
    klass: Optional[int]
    page: Optional[int]
    ideas: list[Idea]
    chapter: Any = None
    chapter_title: Optional[str] = None
    section_id: Optional[str] = None
    medium: Optional[str] = None
    stories: list[list[dict]] = field(default_factory=list)
    # Which idea ids each story tells (the pack's `covers`; a story covers the section's 3-4
    # most important ideas, not all of them).
    story_covers: list[list[str]] = field(default_factory=list)
    terms: list[dict] = field(default_factory=list)  # [{en, ta}] from the pack
    prerequisites: list[dict] = field(default_factory=list)
    exercise_questions: list[dict] = field(default_factory=list)
    pages: list[int] = field(default_factory=list)

    @property
    def idea_ids(self) -> list[str]:
        return [i.id for i in self.ideas]

    def idea(self, idea_id: str) -> Optional[Idea]:
        return next((i for i in self.ideas if i.id == idea_id), None)

    def card(self) -> dict:
        return {"id": self.id, "title_en": self.title_en, "title_ta": self.title_ta,
                "class": self.klass, "chapter": self.chapter, "chapter_title": self.chapter_title,
                "page": self.page, "section_id": self.section_id}

    def keyterms(self, limit: int = 50) -> list[str]:
        """STT keyterms: every idea term, then the pack's term list (English, Latin script)."""
        out: list[str] = []
        seen: set[str] = set()
        for t in [t for i in self.ideas for t in i.terms] + [t.get("en", "") for t in self.terms]:
            t = " ".join(str(t).split())[:64]
            if t and t.lower() not in seen:
                seen.add(t.lower())
                out.append(t)
        return out[:limit]

    def story(self, n: int = 0) -> list[dict]:
        """Story n from the pack's story bank as [{ta, idea_ids}].

        A topic with no story still works: its first STORY_FALLBACK_IDEAS ideas are told in
        their own Tamil lines from the pack (written from the book's text, so grounded, and no
        LLM call or wait), then the lesson goes on to the flip as usual. The gap loop teaches
        the rest, like for a story that covers only some ideas."""
        if self.stories:
            return self.stories[n % len(self.stories)]
        return [{"ta": i.ta, "idea_ids": [i.id]} for i in self.ideas[:STORY_FALLBACK_IDEAS] if i.ta]

    def covers(self, n: int = 0) -> list[str]:
        """Idea ids story n tells. Missing `covers`: the ids tagged on its sentences."""
        if self.stories:
            k = n % len(self.stories)
            if k < len(self.story_covers) and self.story_covers[k]:
                return list(self.story_covers[k])
        return [i for s in self.story(n) for i in s["idea_ids"] if i in self.idea_ids]

    def term_ta(self, en: str) -> Optional[str]:
        low = en.lower()
        for t in self.terms:
            if str(t.get("en", "")).lower() == low and t.get("ta"):
                return str(t["ta"])
        return None


def topic_from_pack(pack: dict, entry: Optional[dict] = None) -> Topic:
    entry = entry or {}
    ideas = [
        Idea(id=str(i["id"]), en=str(i.get("en", "")), ta=str(i.get("ta", "")),
             probe_ta=str(i.get("probe_ta", "")), terms=tuple(str(t) for t in i.get("terms") or []),
             page=i.get("page"), chunk_id=i.get("chunk_id"))
        for i in pack.get("key_ideas") or entry.get("key_ideas") or []
    ]
    idea_ids = {i.id for i in ideas}
    bank = []
    for s in pack.get("story_bank") or []:
        sentences = [{"ta": str(x.get("ta", "")).strip(), "idea_ids": list(x.get("idea_ids") or [])}
                     for x in s.get("sentences") or [] if str(x.get("ta", "")).strip()]
        if not sentences:
            continue
        covers = [str(c) for c in s.get("covers") or [] if str(c) in idea_ids]
        if not covers:
            covers = list(dict.fromkeys(i for x in sentences for i in x["idea_ids"] if i in idea_ids))
        bank.append((not s.get("approved"), sentences, covers))
    # Approved stories first (a teacher checked them), the rest after, order kept.
    bank.sort(key=lambda b: b[0])
    stories = [b[1] for b in bank]
    story_covers = [b[2] for b in bank]
    get = lambda k, d=None: pack.get(k, entry.get(k, d))  # noqa: E731
    return Topic(
        id=str(get("id")), title_en=str(get("title_en", "")), title_ta=str(get("title_ta", "") or ""),
        klass=get("class"), page=get("page"), ideas=ideas, chapter=get("chapter"),
        chapter_title=get("chapter_title"), section_id=get("section_id"), medium=get("medium"),
        stories=stories, story_covers=story_covers, terms=list(pack.get("terms") or []),
        prerequisites=list(pack.get("prerequisites") or []),
        exercise_questions=list(pack.get("exercise_questions") or []),
        pages=list(get("pages", []) or []),
    )


class Library:
    """Topic lookup for the lesson: find by free speech, load a pack, follow prerequisites."""

    def __init__(self, store: BookStore, *, index_getter: Optional[Callable[[], Any]] = None,
                 finder: Optional[Callable[[str, int], list[dict]]] = None) -> None:
        self.store = store
        self._index_getter = index_getter
        self._finder = finder
        self._lock = threading.Lock()
        self._topics: dict[str, Topic] = {}

    @classmethod
    def from_data_dir(cls, data_dir: Path) -> "Library":
        store = BookStore(Path(data_dir))
        index_dir = Path(data_dir) / "index"
        holder: dict = {}

        def index():
            if "i" not in holder:
                holder["i"] = None
                if (index_dir / "meta.json").exists() and (index_dir / "chunks.json").exists():
                    try:
                        from ..book.index import BookIndex

                        holder["i"] = BookIndex(index_dir)
                    except Exception:  # a broken index must not stop a lesson; titles still match
                        holder["i"] = None
            return holder["i"]

        return cls(store, index_getter=index)

    # ---- topics ---------------------------------------------------------------------------
    @property
    def entries(self) -> list[dict]:
        return self.store.topics

    def topic(self, topic_id: str) -> Topic:
        with self._lock:
            if topic_id in self._topics:
                return self._topics[topic_id]
        entry = self.store.by_id.get(topic_id)
        if entry is not None:
            pack = self.store.pack(topic_id)
        else:
            pack = self._pack_file(topic_id)
            if pack is None:
                raise PackNotFound(topic_id)
        topic = topic_from_pack(pack, entry)
        with self._lock:
            self._topics[topic_id] = topic
        return topic

    def section(self, section_id: str) -> Optional[Topic]:
        """The topic for a book section id (a prerequisite may point at a thinner pack too)."""
        entry = self.store.by_section.get(section_id)
        try:
            return self.topic(entry["id"] if entry else section_id)
        except (PackNotFound, OSError, json.JSONDecodeError, KeyError):
            return None

    def _pack_file(self, pack_id: str) -> Optional[dict]:
        if "/" in pack_id or "\\" in pack_id or ".." in pack_id:
            return None
        path = self.store.data_dir / "packs" / f"{pack_id}.json"
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    # ---- finding --------------------------------------------------------------------------
    def _filter(self, cards: list[dict], profile: dict) -> list[dict]:
        """Keep the profile's class (and medium when the index carries one); never filter down
        to nothing, so a student is not left with no cards at all."""
        klass = profile.get("class")
        medium = MEDIUM_CODE.get(str(profile.get("medium") or ""))
        out = cards
        if klass:
            same = [c for c in out if c.get("class") == klass]
            out = same or out
        if medium:
            by_id = self.store.by_id
            same = [c for c in out if by_id.get(c["id"], {}).get("medium") in (None, medium)]
            out = same or out
        return out

    def find(self, speech: str, profile: dict, k: int = 3) -> list[dict]:
        if self._finder is not None:
            cards = self._finder(speech, 12)
        else:
            index = self._index_getter() if self._index_getter else None
            cards = self.store.find_topics(index, speech, k=12)
        return self._filter(cards, profile)[:k]

    def cards_for(self, profile: dict, k: int = 3) -> list[dict]:
        """Some topic cards for the profile's class (used when speech is not available)."""
        cards = [self.store.card(t) for t in self.store.topics]
        return self._filter(cards, profile)[:k]

    def chapter_topics(self, topic: Topic) -> list[Topic]:
        """Topics in the same class and chapter as `topic` (for exam-eve revision)."""
        out = []
        for e in self.store.topics:
            if e.get("class") == topic.klass and e.get("chapter") == topic.chapter:
                try:
                    out.append(self.topic(e["id"]))
                except (PackNotFound, OSError, json.JSONDecodeError):
                    continue
        return out or [topic]
