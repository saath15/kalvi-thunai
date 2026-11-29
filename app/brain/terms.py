"""Near spellings of idea terms in a transcript (accents, STT spelling) and the "unsure" band.

A heard word that sounds like an idea term at 85+ (rapidfuzz ratio on the word or on a coarse
sound key) counts as that term, so "klorofil" is read as "chlorophyll". A word at 60-84 is
"unsure": after scoring, the app asks "<term>-nu sonniya?" about one such word. This compares
words with the topic's own terms; it does not interpret what the student meant.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Optional

from rapidfuzz import fuzz

from ..book.translit import is_tamil, phonetic_key, to_latin

ACCEPT = 85
UNSURE_LOW = 60
_WORD = re.compile(r"[A-Za-z]+|[஀-௿]+")


def sound_key(word: str) -> str:
    w = word.lower()
    if is_tamil(w):
        w = to_latin(w)
    w = re.sub(r"^ch(?=[lr])", "k", w)  # chl-, chr- sound like k
    w = w.replace("y", "i")
    return phonetic_key(w)


def similarity(heard: str, term: str) -> float:
    a, b = heard.lower(), term.lower()
    if is_tamil(a):
        a = to_latin(a)
    return max(fuzz.ratio(a, b), fuzz.ratio(sound_key(heard), sound_key(term)))


@dataclass(frozen=True)
class TermHit:
    heard: str
    term: str
    score: float
    idea_ids: tuple[str, ...]


def _spans(words: list[str], n: int) -> Iterable[tuple[int, str]]:
    for i in range(len(words) - n + 1):
        yield i, " ".join(words[i:i + n])


def term_hits(transcript: str, ideas: Iterable) -> list[TermHit]:
    """Best match per heard span against every idea term (one- and two-word terms)."""
    words = _WORD.findall(transcript)
    by_term: dict[str, list[str]] = {}
    for idea in ideas:
        for t in idea.terms:
            by_term.setdefault(t, []).append(idea.id)
    hits: list[TermHit] = []
    for term, ids in by_term.items():
        n = max(1, len(term.split()))
        best: Optional[TermHit] = None
        for _, span in _spans(words, n):
            if len(span) < 4:
                continue
            s = similarity(span, term)
            if best is None or s > best.score:
                best = TermHit(span, term, s, tuple(ids))
        if best is not None and best.score >= UNSURE_LOW:
            hits.append(best)
    return hits


def normalize(transcript: str, ideas: Iterable) -> tuple[str, list[TermHit]]:
    """Rewrite near spellings (85+) to the book term. Returns (text, accepted hits)."""
    accepted = [h for h in term_hits(transcript, ideas)
                if h.score >= ACCEPT and h.heard.lower() != h.term.lower()]
    text = transcript
    for h in sorted(accepted, key=lambda h: -len(h.heard)):
        text = re.sub(rf"(?<![A-Za-z஀-௿]){re.escape(h.heard)}(?![A-Za-z஀-௿])", h.term, text)
    return text, accepted


def _plain(a: str, b: str) -> float:
    a = a.lower()
    if is_tamil(a):
        a = to_latin(a)
    return fuzz.ratio(a, b.lower())


def unsure_hits(transcript: str, ideas: Iterable, skip_ids: set[str]) -> list[TermHit]:
    """Heard words 60-84 similar to a term of an idea that is not covered yet.

    The coarse sound key only helps accept near spellings; for "unsure" the plain spelling
    must be 60-84 similar, word by word, so everyday Tamil words do not trigger the question."""
    out = []
    for h in term_hits(transcript, ideas):
        if set(h.idea_ids) <= skip_ids or h.score >= ACCEPT:
            continue
        heard, term = h.heard.split(), h.term.split()
        if len(heard) != len(term):
            continue
        if not all(_plain(x, y) >= UNSURE_LOW for x, y in zip(heard, term)):
            continue
        if UNSURE_LOW <= _plain(h.heard, h.term) < ACCEPT:
            out.append(h)
    return sorted(out, key=lambda h: -h.score)
