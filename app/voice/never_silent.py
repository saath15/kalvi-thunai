"""Never-silent timing rules as pure logic: feed events with timestamps, poll for decisions.

ThinkingFiller (spec step 5): while the app works on something, a filler plays within 1 second;
if the result is not in within 4 seconds the filler repeats.

PauseFiller (spec step 4): while the student teaches, a pause of 2+ seconds plays "mm" or
"aprom enna?", at most once per 10 seconds. Timers start at the student's first word and the
app's own filler clips never reset them.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

_EPS = 1e-6


@dataclass
class ThinkingFiller:
    first_after_s: float = 0.6
    repeat_every_s: float = 4.0
    max_fillers: int = 3
    _started: Optional[float] = None
    _count: int = 0

    def start(self, now: float) -> None:
        self._started = now
        self._count = 0

    def done(self) -> None:
        self._started = None

    @property
    def active(self) -> bool:
        return self._started is not None

    def poll(self, now: float) -> bool:
        """True when a filler should play now."""
        if self._started is None or self._count >= self.max_fillers:
            return False
        due = self.first_after_s if self._count == 0 else self.repeat_every_s * self._count
        if now - self._started + _EPS >= due:
            self._count += 1
            return True
        return False


@dataclass
class PauseFiller:
    pause_s: float = 2.0
    min_gap_s: float = 10.0
    phrases: tuple[str, ...] = ("filler_mm", "filler_aprom")
    _first_word: bool = False
    _speaking: bool = False
    _quiet_since: Optional[float] = None
    _last_filler: Optional[float] = None
    _next: int = field(default=0)

    def reset(self) -> None:
        self._first_word = False
        self._speaking = False
        self._quiet_since = None
        self._last_filler = None

    def speech_started(self, now: float) -> None:
        self._first_word = True
        self._speaking = True
        self._quiet_since = None

    def speech_ended(self, now: float) -> None:
        if self._speaking or self._first_word:
            self._speaking = False
            self._quiet_since = now

    def silence_s(self, now: float) -> float:
        if not self._first_word or self._speaking or self._quiet_since is None:
            return 0.0
        return now - self._quiet_since

    def poll(self, now: float) -> Optional[str]:
        """The phrase id to play now, or None. Playing it does not reset the silence timer."""
        if self.silence_s(now) + _EPS < self.pause_s:
            return None
        if self._last_filler is not None and now - self._last_filler + _EPS < self.min_gap_s:
            return None
        if self._last_filler is not None and self._last_filler >= (self._quiet_since or 0):
            return None  # one filler per pause
        self._last_filler = now
        phrase = self.phrases[self._next % len(self.phrases)]
        self._next += 1
        return phrase
