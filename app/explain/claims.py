"""Claim check: is a science claim supported by the chunk it cites?

The score mixes a fuzzy match (rapidfuzz) with content-term overlap: the share of the claim's
content words (English or Tamil, with a prefix match for Tamil endings) found in the chunk. Any
number in the claim must also appear in the chunk. THRESHOLD is calibrated on the real Class 8
chunks by scripts/calibrate_claims.py (see docs/api-explain.md, "Calibration").
"""

from __future__ import annotations

import re
from typing import Iterable, Optional

from rapidfuzz import fuzz

from .types import Claim, Source

THRESHOLD = 0.72  # calibrated on real Class 8 chunks: see scripts/calibrate_claims.py, docs/api-explain.md
_WORD = re.compile(r"[A-Za-z]+|[஀-௿]+")
_NUM = re.compile(r"\d+(?:[.,]\d+)?")
STOP = set("""a an the of to in on at by for from with and or but is are was were be been being
it its this that these those as into than then so such can could may might will would shall
should do does did has have had not no also very more most some any each every which who whom
what when where why how there their they them we you he she his her our your i me my one two
called known used use uses using make makes made like only both other another all thing things""".split())
# Common Tamil function words and endings-only tokens (not science content).
STOP_TA = set("""ஒரு இது அது இந்த அந்த என்று என்பது மற்றும் மேலும் ஆனால் போன்ற உள்ள உள்ளது
உள்ளன இருக்கும் இருக்கிறது ஆகும் ஆகியவை என்ன எப்படி ஏன் நாம் நமது அவை இவை""".split())


def _tokens(text: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(text)]


def content_terms(text: str) -> list[str]:
    out = []
    for w in _tokens(text):
        if w in STOP or w in STOP_TA:
            continue
        if w.isascii() and len(w) < 3:
            continue
        if not w.isascii() and len(w) < 2:
            continue
        out.append(w)
    return out


def _has(term: str, source_tokens: set[str], source_prefixes: set[str]) -> bool:
    if term in source_tokens:
        return True
    if term.isascii():
        stem = term[:-1] if term.endswith("s") and len(term) > 4 else term
        return stem in source_tokens or (len(stem) >= 6 and stem[:6] in source_prefixes)
    return len(term) >= 3 and term[:4] in source_prefixes  # Tamil: same stem, other ending


def support_score(claim: str, source_text: str) -> float:
    c, s = claim.strip().lower(), source_text.strip().lower()
    if not c or not s:
        return 0.0
    toks = set(_tokens(s))
    prefixes = {t[:6] if t.isascii() else t[:4] for t in toks}
    terms = content_terms(c)
    overlap = (sum(1 for t in terms if _has(t, toks, prefixes)) / len(terms)) if terms else 0.0
    fuzzy = max(fuzz.partial_ratio(c, s), fuzz.token_set_ratio(c, s)) / 100.0
    return round(0.5 * fuzzy + 0.5 * overlap, 3)


def numbers_ok(claim: str, source_text: str) -> bool:
    have = set(_NUM.findall(source_text))
    return all(n in have for n in _NUM.findall(claim))


def check_claim(claim: Claim, sources: dict[str, Source], threshold: float = THRESHOLD) -> Claim:
    src = sources.get(claim.chunk_id)
    if src is None:
        # A wrong or garbled id: the claim may still stand, but only on a source that really
        # supports it (same threshold and number rule), and the citation then names that source.
        best, _score = best_source(claim.text, sources.values())
        if best is None:
            return claim.model_copy(update={"supported": False, "score": 0.0})
        src = sources[best]
        claim = claim.model_copy(update={"chunk_id": best})
    score = support_score(claim.text, src.text)
    ok = score >= threshold and numbers_ok(claim.text, src.text)
    return claim.model_copy(update={"supported": ok, "score": score})


def numbers_in_sources(text: str, sources: Iterable[Source]) -> bool:
    """For example sentences: any number must come from the sources (no new facts)."""
    nums = _NUM.findall(text)
    if not nums:
        return True
    have: set[str] = set()
    for s in sources:
        have |= set(_NUM.findall(s.text))
    return all(n in have for n in nums)


def best_source(claim_text: str, sources: Iterable[Source]) -> tuple[Optional[str], float]:
    best, score = None, 0.0
    for s in sources:
        sc = support_score(claim_text, s.text)
        if sc > score:
            best, score = s.id, sc
    return best, score
