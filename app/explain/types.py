"""Shared types of the explanation ladder (the interface other packages code against)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

Level = Literal[1, 2, 3, 4]
LEVEL_NAMES = {1: "book", 2: "everyday", 3: "child", 4: "break_down"}
# Why nothing (or only a hint) was explained. "distress" must go to the Tele-MANAS flow (brain).
Refusal = Literal["distress", "personal", "unsafe", "cheating"]


class Source(BaseModel):
    """One piece of grounding: a retrieved textbook chunk or a pack key idea."""
    id: str                                  # chunk id (or "<topic>#<idea>" for an idea)
    text: str
    page: Optional[int] = None               # printed page
    topic_id: Optional[str] = None
    klass: Optional[int] = None
    medium: Optional[str] = None
    url: Optional[str] = None                # web passages only
    title: Optional[str] = None
    source_name: Optional[str] = None        # e.g. "Tamil Wikipedia"


class Citation(BaseModel):
    page: Optional[int] = None
    chunk_id: str
    topic_id: Optional[str] = None
    source: Optional[str] = None             # web: "Tamil Wikipedia", "NCERT", ...
    url: Optional[str] = None
    title: Optional[str] = None


class Claim(BaseModel):
    text: str                                # the science claim, worded like its source
    chunk_id: str
    supported: bool = False
    score: float = 0.0


class Sentence(BaseModel):
    text: str                                # one sentence to speak, in the talk language
    kind: Literal["science", "example", "question", "say"] = "science"
    claims: list[Claim] = Field(default_factory=list)
    verified: bool = False                   # science: every claim supported; others: passed guards
    step: Optional[int] = None               # level 3/4 step number


class Step(BaseModel):
    """One tiny step of a level 3 (or level 4) explanation; ask "புரிஞ்சுதா?" after each."""
    index: int
    sentences: list[str]
    check: str = "புரிஞ்சுதா?"
    about: Optional[str] = None              # prerequisite topic id for level 4 steps


class TopicRef(BaseModel):
    topic_id: str
    title_en: Optional[str] = None
    title_ta: Optional[str] = None
    klass: Optional[int] = None
    page: Optional[int] = None


class CardSource(BaseModel):
    kind: Literal["book", "web"]
    page: Optional[int] = None
    chunk_id: Optional[str] = None
    topic_id: Optional[str] = None
    title: Optional[str] = None
    host: Optional[str] = None
    url: Optional[str] = None


class KeyTerm(BaseModel):
    en: str = Field(min_length=1, max_length=60)
    ta: Optional[str] = Field(default=None, max_length=60)


class CardExample(BaseModel):
    label: str = "Example"
    text: str


class AnswerCard(BaseModel):
    """The learning card shown beside the spoken answer. Built only from verified content."""
    title: str
    short_answer: str = ""
    steps: list[str] = Field(default_factory=list)
    example: Optional[CardExample] = None
    key_terms: list[KeyTerm] = Field(default_factory=list)
    remember_line: Optional[str] = None
    check_question: Optional[str] = None
    sources: list[CardSource] = Field(default_factory=list)
    level: Level = 1
    language: str = "tamil"
    verified: bool = True
    from_model: bool = True                  # false: the fallback card built from sentences
    chip: Optional[str] = None               # e.g. "From Thunai's general knowledge, not your book"
    figures: list[dict] = Field(default_factory=list)  # [{url, page}]: the book's figures on the cited pages


class Explanation(BaseModel):
    level: Level = 1
    level_name: str = "book"
    question: str = ""
    sentences: list[str] = Field(default_factory=list)   # verified only, in speaking order
    detail: list[Sentence] = Field(default_factory=list)  # the same with kinds and claims
    citations: list[Citation] = Field(default_factory=list)
    steps: list[Step] = Field(default_factory=list)       # level 3 and 4
    check_question: Optional[str] = None
    check_idea: Optional[str] = None         # idea id the check question tests, when known
    honest_refusal: bool = False             # "இது உங்க N-ஆம் வகுப்பு புத்தகத்துல இல்ல"
    refusal: Optional[Refusal] = None        # distress/personal/unsafe/cheating
    hint_only: bool = False                  # exercise question: hints, not the answer
    nearest_topic: Optional[TopicRef] = None
    other_class: Optional[int] = None        # the class whose book does cover it, if any
    out_of_class_answer: bool = False        # labelled answer from another class's book
    web_answer: bool = False                 # grounded in trusted web passages (source chips)
    general_knowledge: bool = False          # tier 4: the model's own knowledge (card chip says so)
    unconfirmed: bool = False                # same as general_knowledge (kept for older callers)
    verified: bool = True                    # every spoken science sentence is supported
    claims_total: int = 0
    claims_supported: int = 0
    regenerated: bool = False
    unavailable: bool = False               # the model could not answer: a calm "ask again" card
    timings_ms: dict[str, float] = Field(default_factory=dict)
    card: Optional[AnswerCard] = None
    # Sentences that failed the claim check: never spoken, never serialised (eval/debug only).
    dropped: list[Sentence] = Field(default_factory=list, exclude=True)
    raw: list[str] = Field(default_factory=list, exclude=True)  # model replies (eval/debug only)


class CheckResult(BaseModel):
    understood: bool
    evidence: Optional[str] = None           # quote from the student's answer
    level: Level                              # the ladder level after this answer
    next: Optional[Explanation] = None       # the simpler explanation when not understood
