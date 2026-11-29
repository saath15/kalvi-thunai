"""Explanation ladder (book -> everyday -> child -> break down) with an enforced claim check.

    from app.explain import Ladder, Explanation
    ladder = Ladder(profile)                 # one per student session
    exp = ladder.start("chedi eppadi saapadu seiyudhu?")
    exp = ladder.simpler()                   # "puriyala" -> one level down
    res = ladder.check_answer(transcript)    # understood -> one level back up

See docs/api-explain.md. FakeLadder has the same interface with placeholder text.
"""

from .fake import FakeLadder
from .types import Citation, CheckResult, Explanation, Sentence, Source, Step

__all__ = ["Ladder", "FakeLadder", "Explanation", "Citation", "CheckResult", "Sentence",
           "Source", "Step"]


def __getattr__(name):  # Ladder pulls in the book index lazily
    if name == "Ladder":
        from .ladder import Ladder
        return Ladder
    raise AttributeError(name)
