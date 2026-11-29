"""Turn timers as pure logic. Feed VAD edges and captions with timestamps, poll for decisions.

Teach turn (owner rule B3, replacing spec step 4's silence end): children think mid-sentence,
so a pause never ends the turn. It ends when the student taps "Mudinjidhu / I'm done" (the client
sends lesson.turn_end), when the LLM judges they said they have finished, or at the 4-minute hard
cap (counted from the first word) with a gentle wrap-up line. While they teach the app stays
silent except one soft backchannel after a pause over 6 s, at most once per 15 s. Before the
first word: at 8 s "Paravaala, onnu mattum sollu", at 20 s the story is offered again. The app's
own clips never feed this listener, so they never reset a timer.

Answer turns: probes end after 5 s of silence and count as no answer after 12 s; short answers
(yes/no, topic) end after 2 s of silence.

Noise: an utterance with 4+ s of voice but under 3 transcribed words is noise; its words are
ignored and the turn goes on.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Optional

_EPS = 1e-6


@dataclass(frozen=True)
class TurnSpec:
    kind: str
    end_silence_s: Optional[float] = 5.0  # None: silence never ends the turn
    no_answer_s: Optional[float] = None   # no first word by then: the turn ends empty
    max_s: Optional[float] = None         # hard stop, counted from the first word
    nudge_s: Optional[float] = None       # one nudge before the first word
    offer_s: Optional[float] = None       # offer the story again before the first word
    final_grace_s: float = 2.0            # wait this long for a final that is still coming
    noise_voice_s: float = 4.0
    noise_words: int = 3
    backchannel_s: Optional[float] = None  # a soft "mm" after a pause this long (teach turn)
    backchannel_gap_s: float = 15.0


def teach_spec(t, *, offered: bool = False) -> TurnSpec:
    if offered:  # the story was offered once already: no second offer
        return TurnSpec("teach", end_silence_s=None, max_s=t.teach_max_s,
                        no_answer_s=t.after_offer_s, backchannel_s=t.backchannel_s,
                        backchannel_gap_s=t.backchannel_gap_s)
    return TurnSpec("teach", end_silence_s=None, max_s=t.teach_max_s,
                    nudge_s=t.nudge_s, offer_s=t.offer_s, no_answer_s=t.offer_s + t.after_offer_s,
                    backchannel_s=t.backchannel_s, backchannel_gap_s=t.backchannel_gap_s)


def probe_spec(t) -> TurnSpec:
    return TurnSpec("probe", end_silence_s=t.end_silence_s, no_answer_s=t.probe_no_answer_s,
                    max_s=t.answer_max_s)


def short_spec(t, kind: str = "short") -> TurnSpec:
    return TurnSpec(kind, end_silence_s=t.short_end_s, no_answer_s=t.short_no_answer_s,
                    max_s=t.answer_max_s)


@dataclass
class Timing:
    teach_max_s: float = 240.0      # B3: 4-minute hard cap with a gentle wrap-up
    backchannel_s: float = 6.0
    backchannel_gap_s: float = 15.0
    live_score_s: float = 5.0       # rescore the teach turn after about this much new speech
    end_silence_s: float = 5.0
    nudge_s: float = 8.0
    offer_s: float = 20.0
    after_offer_s: float = 10.0
    probe_no_answer_s: float = 12.0
    answer_max_s: float = 60.0
    short_end_s: float = 2.0
    short_no_answer_s: float = 8.0
    story_tail_s: float = 5.0      # after the story: "Innoru thadava sollu" replays
    tick_s: float = 0.1


@dataclass
class Listener:
    spec: TurnSpec
    started_at: float
    first_word_at: Optional[float] = None
    speaking: bool = False
    speech_started_at: Optional[float] = None
    quiet_since: Optional[float] = None
    finals: list[str] = field(default_factory=list)
    nudged: bool = False
    offered: bool = False
    noise_count: int = 0
    voiced_total: float = 0.0
    last_backchannel: Optional[float] = None
    _voiced: deque = field(default_factory=deque)  # voice seconds of utterances awaiting a final
    _ended: Optional[str] = None

    # ---- feeding --------------------------------------------------------------------------
    def speech_start(self, now: float) -> None:
        if not self.speaking:
            self.speaking = True
            self.speech_started_at = now
            self.quiet_since = None

    def speech_end(self, now: float) -> None:
        if self.speaking:
            self.speaking = False
            if self.speech_started_at is not None:
                self._voiced.append(now - self.speech_started_at)
                self.voiced_total += now - self.speech_started_at
            self.speech_started_at = None
            self.quiet_since = now

    def partial(self, text: str, now: float) -> None:
        if text.strip():
            if self.first_word_at is None:
                self.first_word_at = now
            if not self.speaking:
                self.speech_start(now)

    def final(self, text: str, now: float) -> bool:
        """Take one final caption. Returns False when it was noise (its words are ignored)."""
        text = " ".join(text.split())
        if self.speaking:  # a final with no VAD end: the utterance is over
            self.speech_end(now)
        voiced = self._voiced.popleft() if self._voiced else None
        if self.quiet_since is None or self.quiet_since < now - 30:
            self.quiet_since = now
        if voiced is not None and voiced + _EPS >= self.spec.noise_voice_s and \
                len(text.split()) < self.spec.noise_words:
            self.noise_count += 1
            return False
        if text:
            if self.first_word_at is None:
                self.first_word_at = now
            self.finals.append(text)
        return True

    def end(self, reason: str) -> None:
        self._ended = reason

    @property
    def text(self) -> str:
        return " ".join(self.finals)

    @property
    def heard_anything(self) -> bool:
        return self.first_word_at is not None

    # ---- deciding -------------------------------------------------------------------------
    def poll(self, now: float) -> Optional[str]:
        """'nudge', 'offer' (once each, before the first word), or 'end:<reason>'."""
        if self._ended:
            return f"end:{self._ended}"
        s = self.spec
        if self.first_word_at is not None and s.max_s is not None and \
                now - self.first_word_at + _EPS >= s.max_s:
            return self._finish("max")
        if self.first_word_at is None:
            if self.speaking:
                return None
            waited = now - self.started_at
            if s.no_answer_s is not None and waited + _EPS >= s.no_answer_s:
                return self._finish("no_answer")
            if s.offer_s is not None and not self.offered and waited + _EPS >= s.offer_s:
                self.offered = True
                return "offer"
            if s.nudge_s is not None and not self.nudged and waited + _EPS >= s.nudge_s:
                self.nudged = True
                return "nudge"
            return None
        if self.speaking or self.quiet_since is None:
            return None
        quiet = now - self.quiet_since
        if s.end_silence_s is None:
            if s.backchannel_s is not None and quiet + _EPS >= s.backchannel_s and \
                    (self.last_backchannel is None or
                     (now - self.last_backchannel + _EPS >= s.backchannel_gap_s and
                      self.last_backchannel < self.quiet_since)):
                self.last_backchannel = now
                return "backchannel"
            return None
        if self._voiced and quiet + _EPS < s.end_silence_s + s.final_grace_s:
            return None  # the last utterance's final is still on its way
        if quiet + _EPS >= s.end_silence_s:
            return self._finish("silence")
        return None

    def _finish(self, reason: str) -> str:
        self._ended = reason
        return f"end:{reason}"
