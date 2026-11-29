"""Text clean-up for everything a student says or types before it is stored or shown.

clean_text: Unicode NFC, control characters removed, whitespace collapsed, length capped.
reject_control: raise on control characters (for form fields where silent clean-up would hide abuse).
strip_pii: replace phone numbers, e-mail addresses and links with short tags before a transcript
is stored. Spoken numbers written out in words and street addresses cannot be caught by a pattern,
so transcripts are also never stored for longer than the retention setting.
"""

from __future__ import annotations

import re
import unicodedata

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f​-‏‪-‮⁦-⁩]")
_EMAIL = re.compile(r"[\w.+\-]+@[\w\-]+(?:\.[\w\-]+)+")
_URL = re.compile(r"(?:https?://|www\.)[^\s<>\"']+", re.I)
# Indian mobile numbers (with or without +91 / 0) and any other long digit run with separators.
_MOBILE = re.compile(r"(?<![\w])(?:\+?91[\s\-]?|0[\s\-]?)?[6-9]\d{4}[\s\-]?\d{5}(?![\w])")
_LONG_NUMBER = re.compile(r"(?<![\w])\+?\d(?:[\s\-().]{0,2}\d){8,}(?![\w])")


def has_control_chars(text: str) -> bool:
    return bool(_CONTROL.search(text))


def reject_control(text: str) -> str:
    if has_control_chars(text):
        raise ValueError("control characters are not allowed")
    return text


def clean_text(text: str, max_len: int = 500, *, keep_newlines: bool = False) -> str:
    text = unicodedata.normalize("NFC", str(text))
    text = _CONTROL.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))
    if keep_newlines:
        text = "\n".join(" ".join(line.split()) for line in text.split("\n")).strip()
    else:
        text = " ".join(text.split())
    return text[:max_len]


def strip_pii(text: str) -> str:
    text = _EMAIL.sub("[email]", text)
    text = _URL.sub("[link]", text)
    text = _MOBILE.sub("[phone]", text)
    return _LONG_NUMBER.sub("[number]", text)
