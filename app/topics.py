"""Schema and loader for data/topics.json (real textbook content only).

data/topics.json is built by scripts/build_packs.py from the official Tamil Nadu state board
Class 8 Science book: one entry per teachable section, pointing at its full pack in
data/packs/. Every key idea carries the chunk id and printed page of its evidence.
This module only checks the shape. It never supplies topics of its own.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Optional, Union

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

TAMIL = re.compile(r"[஀-௿]")
LATIN_TERM = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 '\-]*$")


class TopicsError(ValueError):
    """data/topics.json is unreadable or does not match the schema."""


class KeyIdea(BaseModel):
    id: str = Field(min_length=1)
    en: str = Field(min_length=1)
    ta: str
    probe_ta: str
    terms: list[str] = Field(min_length=1)
    # Provenance (present in files built from the book).
    chunk_id: Optional[str] = None
    page: Optional[int] = Field(default=None, ge=1)
    evidence: Optional[str] = None

    @field_validator("ta", "probe_ta")
    @classmethod
    def _tamil_script(cls, value: str) -> str:
        if not TAMIL.search(value):
            raise ValueError("must be written in Tamil script")
        return value

    @field_validator("terms")
    @classmethod
    def _latin_terms(cls, terms: list[str]) -> list[str]:
        bad = [t for t in terms if not LATIN_TERM.match(t)]
        if bad:
            raise ValueError(f"terms must be English in Latin script: {bad}")
        return terms


class Topic(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    id: str = Field(min_length=1)
    title_en: str = Field(min_length=1)
    title_ta: str
    class_: int = Field(alias="class", ge=6, le=10)
    chapter: Union[int, str]
    page: int = Field(ge=1)  # the printed page number
    key_ideas: list[KeyIdea] = Field(min_length=4, max_length=6)
    # Links into the pack and the book (present in files built from the book).
    term: Optional[int] = Field(default=None, ge=1, le=3)
    medium: Optional[str] = Field(default=None, pattern="^(en|ta)$")
    section_id: Optional[str] = None
    chapter_title: Optional[str] = None
    pack: Optional[str] = None
    pages: list[int] = Field(default_factory=list)
    prerequisites: list[str] = Field(default_factory=list)

    @field_validator("title_ta")
    @classmethod
    def _tamil_title(cls, value: str) -> str:
        if not TAMIL.search(value):
            raise ValueError("title_ta must be written in Tamil script")
        return value

    @model_validator(mode="after")
    def _unique_idea_ids(self) -> "Topic":
        ids = [idea.id for idea in self.key_ideas]
        if len(ids) != len(set(ids)):
            raise ValueError(f"duplicate key idea ids in topic {self.id}")
        return self


def parse_topics(raw: object) -> list[Topic]:
    """Validate parsed JSON: a list of topics, or {"topics": [...]}."""
    if isinstance(raw, dict):
        raw = raw.get("topics")
    if not isinstance(raw, list):
        raise TopicsError("topics.json must be a list of topics or an object with a 'topics' list")
    try:
        topics = [Topic.model_validate(item) for item in raw]
    except ValidationError as exc:
        raise TopicsError(str(exc)) from exc
    ids = [t.id for t in topics]
    if len(ids) != len(set(ids)):
        raise TopicsError("duplicate topic ids")
    return topics


def load_topics(path: Path) -> list[Topic]:
    """Load and validate a topics file. Returns [] when the file does not exist yet."""
    if not path.exists():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TopicsError(f"cannot read {path.name}: {exc}") from exc
    return parse_topics(raw)
