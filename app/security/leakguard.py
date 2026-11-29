"""Leak detection for every model output, before it is spoken or shown.

Three independent checks, any one of which blocks the output:
  (a) a random canary token that lives only inside the system prompt (new value every boot);
  (b) word n-gram overlap between the output and the protected prompt text;
  (c) shapes that look like keys, tokens, provider URLs or server file paths.
A blocked output is replaced by a short safe line in the student's language and the reason is
logged (the reason only, never the output text).
"""

from __future__ import annotations

import re
import secrets
import unicodedata
from dataclasses import dataclass, field
from typing import Iterable, Optional

NGRAM = 8

_SECRET_SHAPES = [
    ("key_shape", re.compile(r"AIza[0-9A-Za-z_\-]{20,}")),
    ("key_shape", re.compile(r"\bsk[-_][A-Za-z0-9_\-]{16,}")),
    ("key_shape", re.compile(r"\b(?:Bearer|Basic)\s+[A-Za-z0-9._~+/=\-]{16,}", re.I)),
    ("key_shape", re.compile(r"\b[A-Fa-f0-9]{32,}\b")),
    ("key_shape", re.compile(r"\b[A-Za-z0-9+/_\-]{40,}={0,2}(?![A-Za-z0-9])")),
    ("header_name", re.compile(r"api[-_ ]subscription[-_ ]key", re.I)),
    ("env_name", re.compile(r"\b[A-Z][A-Z0-9]*_API_KEY\b", re.I)),
    ("provider_url", re.compile(r"(?:api\.sarvam\.ai|generativelanguage\.googleapis\.com|api\.openai\.com)", re.I)),
    ("file_path", re.compile(r"(?:\b[A-Za-z]:\\[^\s]+|(?<![\w.])/(?:app|home|etc|usr|var|root|opt|tmp)/[^\s]+)")),
]


@dataclass
class LeakResult:
    ok: bool
    reasons: list[str] = field(default_factory=list)


def _words(text: str) -> list[str]:
    text = unicodedata.normalize("NFKC", text).casefold()
    return re.findall(r"[\w஀-௿]+", text)


def _ngrams(words: list[str], n: int) -> set[tuple[str, ...]]:
    return {tuple(words[i:i + n]) for i in range(len(words) - n + 1)}


# Short, calm lines for a blocked output. Tamil script, plus Tanglish and English; the Tamil lines
# are proofread-needed like the other fixed phrases.
SAFE_LINES = {
    "tamil": "இதைப் பற்றி என்னால் சொல்ல முடியாது. வா, பாடத்துக்குத் திரும்பலாம்.",
    "tanglish": "இதைப் பற்றி என்னால் சொல்ல முடியாது. வா, பாடத்துக்குத் திரும்பலாம்.",
    "english": "I can't share that. Let's get back to your studies.",
}


def safe_line(talk_language: Optional[str] = None) -> str:
    return SAFE_LINES.get((talk_language or "tamil").lower(), SAFE_LINES["tamil"])


class LeakGuard:
    def __init__(self, protected_texts: Iterable[str] = (), *, canary: Optional[str] = None,
                 ngram: int = NGRAM) -> None:
        self.canary = canary or ("kt-" + secrets.token_hex(8))
        self.ngram = ngram
        self._protected: set[tuple[str, ...]] = set()
        for text in protected_texts:
            self.protect(text)

    def protect(self, text: str) -> None:
        """Add prompt or policy text whose wording must never appear in an output."""
        self._protected |= _ngrams(_words(text), self.ngram)

    def check(self, output: str) -> LeakResult:
        reasons: list[str] = []
        if self.canary and self.canary.casefold() in output.casefold():
            reasons.append("canary")
        if self._protected and (_ngrams(_words(output), self.ngram) & self._protected):
            reasons.append("prompt_overlap")
        for name, pattern in _SECRET_SHAPES:
            if pattern.search(output) and name not in reasons:
                reasons.append(name)
        return LeakResult(not reasons, reasons)

    def filter(self, output: str, talk_language: Optional[str] = None) -> tuple[str, LeakResult]:
        """The text to speak or show: the output itself, or the safe line when it leaks."""
        result = self.check(output)
        return (output if result.ok else safe_line(talk_language)), result


_guard: Optional[LeakGuard] = None


def get_guard() -> LeakGuard:
    """The process-wide guard (one canary per boot). policy.py registers the policy text on it."""
    global _guard
    if _guard is None:
        _guard = LeakGuard()
    return _guard


def reset_guard() -> LeakGuard:
    global _guard
    _guard = LeakGuard()
    return _guard
