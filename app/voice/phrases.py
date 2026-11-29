"""Fixed spoken lines from data/phrases.json.

Every line is Tamil script (English words and names are written in Tamil script too) so the
TTS reads it in one consistent voice. Templates carry {placeholders}; the caller must fill them
with Tamil-script values before speaking.
"""

from __future__ import annotations

import json
import re
import string
from dataclasses import dataclass
from pathlib import Path

TAMIL = re.compile(r"[஀-௿]")
LATIN = re.compile(r"[A-Za-z]")


class PhrasesError(ValueError):
    """data/phrases.json is unreadable or a line breaks the rules."""


@dataclass(frozen=True)
class Phrase:
    id: str
    ta: str
    roman: str
    use: str
    template: bool
    en: str = ""  # the English variant, spoken when the reply language is English

    @property
    def fields(self) -> list[str]:
        return [name for _, name, _, _ in string.Formatter().parse(self.ta) if name]

    def text_for(self, language: str | None = None) -> str:
        """The line in the reply language: English when asked and present, else Tamil."""
        return self.en if language == "english" and self.en else self.ta

    def fill(self, language: str | None = None, **values: str) -> str:
        text = self.text_for(language)
        if not self.template:
            return text
        missing = [f for f in self.fields if f not in values]
        if missing:
            raise PhrasesError(f"{self.id}: missing values for {missing}")
        return text.format(**values)


def _check(item: object) -> Phrase:
    if not isinstance(item, dict):
        raise PhrasesError("each phrase must be an object")
    pid = str(item.get("id") or "").strip()
    ta = str(item.get("ta") or "").strip()
    if not pid or not ta:
        raise PhrasesError("each phrase needs an id and a ta line")
    phrase = Phrase(
        id=pid,
        ta=ta,
        roman=str(item.get("roman") or ""),
        use=str(item.get("use") or ""),
        template=bool(item.get("template", False)),
        en=str(item.get("en") or "").strip(),
    )
    if phrase.en:
        en_fields = sorted(n for _, n, _, _ in string.Formatter().parse(phrase.en) if n)
        if en_fields != sorted(phrase.fields):
            raise PhrasesError(f"{pid}: the English line must have the same {{fields}} as the Tamil one")
    if phrase.template != bool(phrase.fields):
        raise PhrasesError(f"{pid}: 'template' must be true exactly when the line has {{fields}}")
    fixed_text = re.sub(r"\{[a-z_]+\}", "", ta)
    if LATIN.search(fixed_text):
        raise PhrasesError(f"{pid}: the line must be Tamil script only")
    if not TAMIL.search(fixed_text):
        raise PhrasesError(f"{pid}: the line has no Tamil script")
    return phrase


def load_phrases(path: Path) -> dict[str, Phrase]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PhrasesError(f"cannot read {path.name}: {exc}") from exc
    items = raw.get("phrases") if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        raise PhrasesError("phrases.json must hold a 'phrases' list")
    phrases = [_check(item) for item in items]
    ids = [p.id for p in phrases]
    if len(ids) != len(set(ids)):
        raise PhrasesError("duplicate phrase ids")
    return {p.id: p for p in phrases}
