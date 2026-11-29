"""Username rules and suggestions.

A username is 3 to 20 characters of a-z, 0-9, "_" or ".", starting with a letter or digit, and is
unique without regard to case. Suggestions start from the display name: Tamil script is
transliterated to Latin first (கவின் -> kavin), then clashes get a number appended.
"""

from __future__ import annotations

import re
import sqlite3
import unicodedata

from ..book.translit import is_tamil, to_latin

USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9_.]{2,19}$")
MAX_LEN = 20


def normalise(username: str) -> str:
    return (username or "").strip().lower()


def is_valid(username: str) -> bool:
    return bool(USERNAME_RE.match(normalise(username)))


def _latin_words(name: str) -> list[str]:
    text = to_latin(name) if is_tamil(name) else name
    # Strip accents (é -> e), then keep only a-z0-9 inside each word.
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    words = [re.sub(r"[^a-z0-9]", "", w) for w in re.split(r"[\s._\-]+", text)]
    return [w for w in words if w]


def _bases(name: str) -> list[str]:
    words = _latin_words(name)
    if not words:
        return ["student"]
    first = words[0][:MAX_LEN]
    out = [first]
    if len(words) > 1:
        out.append((words[0] + words[1])[:MAX_LEN])
        out.append((words[0] + "." + words[1])[:MAX_LEN])
        out.append((words[0] + words[-1][0])[:MAX_LEN])
    if len(first) < 3:
        out = [(b + "student")[:MAX_LEN] if len(b) < 3 else b for b in out]
    seen: list[str] = []
    for b in out:
        b = b.strip("._")
        if is_valid(b) and b not in seen:
            seen.append(b)
    return seen or ["student"]


def taken(db: sqlite3.Connection, username: str) -> bool:
    return db.execute("SELECT 1 FROM profiles WHERE username = ? COLLATE NOCASE",
                      (normalise(username),)).fetchone() is not None


def suggest(db: sqlite3.Connection, name: str, limit: int = 5) -> list[str]:
    """Up to `limit` free usernames built from `name`, plain forms first, then numbered ones."""
    bases = _bases(name)
    out: list[str] = []
    for b in bases:
        if not taken(db, b) and b not in out:
            out.append(b)
    n = 1
    while len(out) < limit and n < 10000:
        for b in bases:
            cand = f"{b[:MAX_LEN - len(str(n))]}{n}"
            if is_valid(cand) and cand not in out and not taken(db, cand):
                out.append(cand)
                break
        n += 1
    return out[:limit]
