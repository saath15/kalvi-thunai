"""The reply languages and what a wrong one looks like. The student's choice is the only thing that
picks a language; hearing another one never switches it.

Default: Tanglish written in Latin letters, the way Chennai students talk. The older Sarvam voice
needs Tamil words in Tamil letters, so its description differs.
"""

from __future__ import annotations

import re

from typing import Iterable

from ..provider import gemini_active

EXTRA = ("hindi", "telugu", "malayalam", "kannada")
CHOICES = ("tanglish", "tamil", "english") + EXTRA
DEFAULT = "tanglish"
LATIN_TANGLISH = ("Tanglish written only in Latin letters: English sentences with natural Tamil words, the "
                  'way Chennai students talk ("Photosynthesis-na simple-ah, plants sunlight vechu food prepare '
                  'pannum"). Put Tamil words (na, dhaan, irukku, pannum, vechu, appo) in EVERY sentence; '
                  'acknowledge with "Ok", never "Sari" or "Seri"; '
                  'never Tamil script and never plain English')
NAMES = {"tamil": "Tamil, in Tamil script (science words may stay in English)",
         "english": "English only",
         "hindi": "Hindi, in Devanagari script (science words may stay in English)",
         "telugu": "Telugu, in Telugu script (science words may stay in English)",
         "malayalam": "Malayalam, in Malayalam script (science words may stay in English)",
         "kannada": "Kannada, in Kannada script (science words may stay in English)"}
VOICE_CODES = {"tamil": "ta-IN", "hindi": "hi-IN", "telugu": "te-IN", "malayalam": "ml-IN", "kannada": "kn-IN"}
# Script ranges, so a reply in the chosen language's own script is never mistaken for a mis-hearing.
SCRIPTS = {"tamil": (0x0B80, 0x0BFF), "hindi": (0x0900, 0x097F), "telugu": (0x0C00, 0x0C7F),
           "kannada": (0x0C80, 0x0CFF), "malayalam": (0x0D00, 0x0D7F)}
# Scripts that are never Tamil or English: in this app they are almost always a mis-hearing.
_OTHER_SCRIPT = re.compile(
    "[\\u0900-\\u0b7f\\u0c00-\\u0dff\\u0e00-\\u0eff\\u0400-\\u04ff\\u0600-\\u06ff\\u3040-\\u30ff"
    "\\u3400-\\u9fff\\uac00-\\ud7af]")


def describe(choice: str) -> str:
    if choice == "tanglish":
        return LATIN_TANGLISH if gemini_active() else "Tanglish (Tamil in Tamil script with English words)"
    return NAMES.get(choice, LATIN_TANGLISH)


def voice_code(choice: str) -> str:
    """The speech language the voice is set to."""
    return VOICE_CODES.get(choice, "en-IN")


def rule(choice: str) -> str:
    return (f"Reply ONLY in {describe(choice)}. Never use any other language or script, unless they "
            "explicitly ask for it.")


def other_script(text: str, allow: Iterable[str] = ()) -> bool:
    """Mostly letters from a script that is neither Tamil nor English (nor one the student chose)."""
    letters = [ch for ch in text if ch.isalpha()]
    if not letters:
        return False
    ranges = [SCRIPTS[a] for a in allow if a in SCRIPTS]
    stray = [ch for ch in _OTHER_SCRIPT.findall(text) if not any(lo <= ord(ch) <= hi for lo, hi in ranges)]
    return len(stray) >= max(2, 0.3 * len(letters))
