"""Deterministic Tamil-to-Latin transliteration and a phonetic key for Tanglish matching.

indic-transliteration's Tamil scheme voices consonants contextually ("gh", "jh", "bh"), which is
far from how students type Tamil in Latin letters, so this module uses a fixed table that
follows common Tanglish spelling (இலை -> ilai, தண்ணீர் -> thanniir, வேர் -> veer).

`phonetic_key` folds both sides (a Tanglish word the student said, and a transliterated book
term) into a coarse key: long vowels shortened, e/i and o/u merged, voiced/unvoiced pairs merged,
doubled letters collapsed. "elai" and "ilai" both become "ilai".
"""

from __future__ import annotations

import re
import unicodedata

_VOWELS = {
    "அ": "a", "ஆ": "aa", "இ": "i", "ஈ": "ii", "உ": "u", "ஊ": "uu",
    "எ": "e", "ஏ": "ee", "ஐ": "ai", "ஒ": "o", "ஓ": "oo", "ஔ": "au",
}
_SIGNS = {
    "ா": "aa", "ி": "i", "ீ": "ii", "ு": "u", "ூ": "uu", "ெ": "e", "ே": "ee",
    "ை": "ai", "ொ": "o", "ோ": "oo", "ௌ": "au",
}
_CONSONANTS = {
    "க": "k", "ங": "ng", "ச": "s", "ஞ": "nj", "ட": "d", "ண": "n", "த": "th", "ந": "n",
    "ப": "p", "ம": "m", "ய": "y", "ர": "r", "ல": "l", "வ": "v", "ழ": "zh", "ள": "l",
    "ற": "r", "ன": "n", "ஜ": "j", "ஷ": "sh", "ஸ": "s", "ஹ": "h", "க்ஷ": "ksh",
}
_VIRAMA = "்"
_TAMIL_CHAR = re.compile(r"[஀-௿]")


def is_tamil(text: str) -> bool:
    return bool(_TAMIL_CHAR.search(text or ""))


def tamil_ratio(text: str) -> float:
    """Share of letters in `text` that are Tamil script (0..1). Digits/space/punct ignored."""
    letters = [c for c in text if c.isalpha() or "஀" <= c <= "௿"]
    if not letters:
        return 0.0
    return sum(1 for c in letters if "஀" <= c <= "௿") / len(letters)


def to_latin(text: str) -> str:
    """Tamil script -> Tanglish-style Latin. Non-Tamil characters pass through unchanged."""
    text = unicodedata.normalize("NFC", text)
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in _CONSONANTS:
            base = _CONSONANTS[ch]
            nxt = text[i + 1] if i + 1 < n else ""
            if nxt == _VIRAMA:
                out.append(base)
                i += 2
                continue
            if nxt in _SIGNS:
                out.append(base + _SIGNS[nxt])
                i += 2
                continue
            out.append(base + "a")
            i += 1
            continue
        if ch in _VOWELS:
            out.append(_VOWELS[ch])
        elif ch == "ஃ":
            out.append("h")
        elif ch in _SIGNS or ch == _VIRAMA:
            pass  # stray sign
        else:
            out.append(ch)
        i += 1
    return "".join(out)


_KEY_RULES = [
    ("zh", "l"), ("sh", "s"), ("ch", "s"), ("th", "t"), ("dh", "t"), ("ph", "p"),
    ("kh", "k"), ("gh", "k"), ("bh", "p"), ("nj", "n"), ("ng", "n"),
    ("d", "t"), ("g", "k"), ("b", "p"), ("j", "s"), ("c", "s"), ("f", "p"), ("w", "v"),
    ("q", "k"), ("x", "ks"), ("z", "s"),
    ("aa", "a"), ("ee", "i"), ("ii", "i"), ("oo", "u"), ("uu", "u"),
    ("e", "i"), ("o", "u"),
]


def phonetic_key(word: str) -> str:
    """Coarse sound key shared by Tanglish spellings and transliterated Tamil."""
    w = word.lower()
    if is_tamil(w):
        w = to_latin(w)
    w = re.sub(r"[^a-z]", "", w)
    for a, b in _KEY_RULES:
        w = w.replace(a, b)
    w = re.sub(r"(.)\1+", r"\1", w)  # collapse doubles
    w = w.replace("h", "")
    return w
