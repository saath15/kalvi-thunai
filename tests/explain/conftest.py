"""Fake retriever and fake LLM with opaque ids and placeholder text (no real science content)."""

import json
from typing import Callable, Optional

import pytest

from app.explain.types import Source

SRC_A = Source(id="chunk-a", text="Placeholder alpha statement: the zorb unit holds seven blips. "
               "The zorb unit glows when warm.", page=42, topic_id="topic-1", klass=8, medium="ta")
SRC_B = Source(id="chunk-b", text="Placeholder beta statement: a blip moves from the zorb to the "
               "quix.", page=43, topic_id="topic-1", klass=8, medium="ta")
SRC_OTHER = Source(id="chunk-9", text="Placeholder gamma statement: the vexel ring turns slowly.",
                   page=7, topic_id="topic-9", klass=9, medium="ta")
SRC_PRE = Source(id="topic-pre#pre-i1", text="Placeholder prerequisite: a blip is a tiny part.",
                 page=5, topic_id="topic-pre", klass=6)
TOPICS = {
    "topic-1": {"id": "topic-1", "title_en": "Title one", "title_ta": "தலைப்பு ஒன்று", "class": 8,
                "page": 42, "prerequisites": ["topic-pre", "topic-pre2"],
                "key_ideas": [{"id": "i1", "en": "Placeholder idea one", "probe_ta": "கேள்வி ஒன்று?",
                               "page": 42}]},
    "topic-pre": {"id": "topic-pre", "title_en": "Pre", "class": 6, "page": 5},
    "topic-pre2": {"id": "topic-pre2", "title_en": "Pre two", "class": 7, "page": 9},
}


class FakeRetriever:
    def __init__(self, own=(SRC_A, SRC_B), confident=True, any_class=None, any_confident=False):
        self.own, self.confident = list(own), confident
        self.any_class, self.any_confident = list(any_class or []), any_confident
        self.calls = []

    def search(self, query, *, klass, medium, k=4):
        self.calls.append((query, klass))
        if klass is None:
            return self.any_class, self.any_confident
        return self.own, self.confident

    def topic(self, topic_id):
        return TOPICS.get(topic_id)

    def topic_for(self, source):
        return TOPICS.get(source.topic_id)

    def idea_sources(self, topic_id, idea_id=None):
        if topic_id == "topic-1":
            return [Source(id="topic-1#i1", text="Placeholder idea one", page=42, topic_id="topic-1"),
                    SRC_A]
        if topic_id == "topic-pre":
            return [SRC_PRE]
        if topic_id == "topic-pre2":
            return [Source(id="topic-pre2#p", text="Placeholder second prerequisite.", page=9)]
        return []


def jl(*objs) -> str:
    return "\n".join(json.dumps(o, ensure_ascii=False) for o in objs) + "\n"


def sci(text, *claims, step=None):
    o = {"t": "s", "k": "science", "text": text,
         "claims": [{"c": c, "id": i} for c, i in claims]}
    if step:
        o["step"] = step
    return o


def ex(text, step=None):
    o = {"t": "s", "k": "example", "text": text}
    if step:
        o["step"] = step
    return o


OK = {"t": "status", "v": "ok"}


class FakeLLM:
    """`gen` answers ladder generations in order; safety/check calls get their own replies."""

    def __init__(self, *gen: str, safety: str = "ok", check: Optional[dict] = None,
                 piece: int = 7, light_bad=None) -> None:
        self.gen = list(gen)
        self.safety_status = safety
        self.check_reply = check or {"understood": False, "evidence": ""}
        self.piece = piece
        self.light_bad = list(light_bad or [])  # one list of bad indexes per light check
        self.calls: list[tuple[str, list]] = []
        self.consumed = 0  # stream pieces handed out so far

    def _kind(self, messages) -> str:
        sys_ = messages[0]["content"]
        if "Classify a school student's question" in sys_:
            return "safety"
        if "A student answered a quick check" in sys_:
            return "check"
        if "You double-check a short explanation" in sys_:
            return "light"
        return "gen"

    def complete(self, messages, *, max_tokens=600, json_mode=False):
        kind = self._kind(messages)
        self.calls.append((kind, messages))
        if kind == "safety":
            return json.dumps({"status": self.safety_status})
        if kind == "check":
            return json.dumps(self.check_reply, ensure_ascii=False)
        if kind == "light":
            return json.dumps({"bad": self.light_bad.pop(0) if self.light_bad else []})
        return self.gen.pop(0) if len(self.gen) > 1 else self.gen[0]

    def stream(self, messages, *, max_tokens=600):
        self.calls.append(("stream", messages))
        text = self.gen.pop(0) if len(self.gen) > 1 else self.gen[0]
        for i in range(0, len(text), self.piece):
            self.consumed += 1
            yield text[i:i + self.piece]

    def kinds(self):
        return [k for k, _ in self.calls]


@pytest.fixture
def profile():
    return {"id": 1, "class": 8, "medium": "tamil", "talk_language": "tamil"}
