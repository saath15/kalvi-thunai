"""FakeLadder: same interface as Ladder, no LLM, no retrieval. For other packages' tests and for
wiring the voice flow before real packs land. Every string is an obvious placeholder."""

from __future__ import annotations

from typing import Iterator, Optional

from .types import LEVEL_NAMES, Citation, CheckResult, Explanation, Sentence, Step


class FakeLadder:
    def __init__(self, profile=None, retriever=None, llm=None, progress=None, *,
                 refuse: Optional[str] = None, honest_refusal: bool = False) -> None:
        self.profile = profile
        self.level = 0
        self.question: Optional[str] = None
        self.idea: Optional[tuple[str, str]] = None
        self._refuse = refuse
        self._honest = honest_refusal
        self._step = 0

    def _make(self) -> Explanation:
        lvl = self.level
        if self._refuse:
            return Explanation(level=lvl, level_name=LEVEL_NAMES[lvl], question=self.question or "",
                               refusal=self._refuse, sentences=[f"[fake refusal {self._refuse}]"])
        if self._honest:
            return Explanation(level=lvl, level_name=LEVEL_NAMES[lvl], question=self.question or "",
                               honest_refusal=True, sentences=["[fake: not in your book]"])
        sents = [f"[fake level {lvl} sentence {i}]" for i in (1, 2)]
        steps = ([Step(index=i, sentences=[f"[fake step {i}]"]) for i in range(1, 4)]
                 if lvl >= 3 else [])
        return Explanation(level=lvl, level_name=LEVEL_NAMES[lvl], question=self.question or "",
                           sentences=sents, detail=[Sentence(text=s, verified=True) for s in sents],
                           citations=[Citation(page=1, chunk_id="fake-chunk-1", topic_id="fake-topic")],
                           steps=steps, check_question="[fake check question]",
                           verified=True, claims_total=2, claims_supported=2)

    def start(self, question: Optional[str] = None, *, idea: Optional[tuple[str, str]] = None
              ) -> Explanation:
        self.question, self.idea, self.level, self._step = question, idea, 1, 0
        return self._make()

    def simpler(self) -> Explanation:
        self.level = min(4, max(1, self.level) + 1)
        self._step = 0
        return self._make()

    def stream_start(self, question=None, *, idea=None) -> Iterator[dict]:
        yield from _events(self.start(question, idea=idea))

    def stream_simpler(self) -> Iterator[dict]:
        yield from _events(self.simpler())

    def check_answer(self, transcript: str) -> CheckResult:
        if "[ok]" in transcript:
            self.level = max(1, self.level - 1)
            return CheckResult(understood=True, evidence="[ok]", level=self.level)
        nxt = self.simpler()
        return CheckResult(understood=False, level=self.level, next=nxt)

    def step_reply(self, understood: bool) -> Optional[Step]:
        if understood:
            self._step += 1
            return Step(index=self._step + 1, sentences=[f"[fake step {self._step + 1}]"]) \
                if self._step < 3 else None
        return Step(index=self._step + 1, sentences=[f"[fake step {self._step + 1}, said another way]"])

    def reset(self) -> None:
        self.level, self.question, self.idea, self._step = 0, None, None, 0


def _events(exp: Explanation) -> Iterator[dict]:
    for i, s in enumerate(exp.sentences):
        yield {"type": "sentence", "index": i, "text": s, "kind": "science",
               "citations": [c.model_dump() for c in exp.citations]}
    yield {"type": "final", "explanation": exp}
