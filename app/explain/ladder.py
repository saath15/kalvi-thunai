"""The explanation ladder: book -> everyday -> child -> break down, every sentence verified.

Source order for a doubt: (a) the student's own class book, (b) another class's book in our
index, (c) careful research on trusted websites (app/explain/research.py), (d) last resort: a
best-effort explanation clearly marked as not confirmed. Science sentences from (a)-(c) are
spoken only when every claim they make is supported by the cited source (app/explain/claims.py).
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator, Optional, Protocol

from concurrent.futures import ThreadPoolExecutor

from rapidfuzz import fuzz

from ..config import ROOT
from . import claims as C
from . import prompts
from .retrieval import BookRetriever, Retriever, prerequisite_ids, probe_for, topic_ref
from pydantic import BaseModel, Field, ValidationError

from .types import (LEVEL_NAMES, AnswerCard, CardExample, CardSource, CheckResult, Citation, Claim,
                    Explanation, KeyTerm, Sentence, Source, Step, TopicRef)


class _ClaimIn(BaseModel):
    c: str = Field(min_length=1)
    id: str = Field(min_length=1)


class _CardLine(BaseModel):
    """The model's card line, validated like a tool call."""
    title: str = Field(min_length=1, max_length=120)
    key_terms: list[KeyTerm] = Field(default_factory=list)
    remember: Optional[str] = Field(default=None, max_length=300)
    remember_claims: list[_ClaimIn] = Field(default_factory=list)

log = logging.getLogger("kt.explain")

TALKS = ("tamil", "tanglish", "english")
REFUSALS = ("distress", "personal", "unsafe", "cheating")
_DIGIT = re.compile(r"\d")

# Fixed spoken lines (output only), per talk language.
LINES: dict[str, dict[str, str]] = {
    "not_in_book": {
        "tamil": "இது உங்க {k}-ஆம் வகுப்பு புத்தகத்துல இல்ல.",
        "tanglish": "Idhu unga Class {k} book-la illa.",
        "english": "This is not in your Class {k} book.",
    },
    "other_class": {
        "tamil": "இது உங்க {k}-ஆம் வகுப்பு புத்தகத்துல இல்ல, ஆனா {n}-ஆம் வகுப்பு புத்தகத்துல இருக்கு. சிம்பிளா சொல்றேன்:",
        "tanglish": "Idhu unga Class {k} book-la illa, aana Class {n} book-la irukku. Simple-a solren:",
        "english": "This is not in your Class {k} book, but it is in the Class {n} book. Simply put:",
    },
    "web": {
        "tamil": "இது உங்க புத்தகத்துல இல்ல. நான் நம்பகமான sources-ல பார்த்து சொல்றேன்:",
        "tanglish": "Idhu unga book-la illa. Naan trusted sources-la paarthu solren:",
        "english": "This is not in your book. I checked trusted sources:",
    },
    "chip_general": {
        "tamil": "துணையின் பொது அறிவிலிருந்து, உங்க புத்தகத்துல இல்ல",
        "tanglish": "Thunai-oda general knowledge-la irundhu, unga book-la illa",
        "english": "From Thunai's general knowledge, not your book",
    },
    "chip_web": {
        "tamil": "நம்பகமான sources-ல இருந்து, உங்க புத்தகத்துல இல்ல",
        "tanglish": "Trusted sources-la irundhu, unga book-la illa",
        "english": "From trusted sources, not your book",
    },
    "chip_other_class": {
        "tamil": "{n}-ஆம் வகுப்பு புத்தகத்துல இருந்து",
        "tanglish": "Class {n} book-la irundhu",
        "english": "From the Class {n} book",
    },
    "related": {
        "tamil": "இதுக்கு நெருக்கமான தலைப்பு {t}, பக்கம் {p}. அதை சேர்ந்து படிக்கலாமா?",
        "tanglish": "Idhukku close-ana topic {t}, page {p}. Adhai sernthu padikkalama?",
        "english": "The closest topic to this is {t}, page {p}. Shall we study it together?",
    },
    "nearest": {
        "tamil": "பக்கத்துல இருக்கற தலைப்பு: {t}, பக்கம் {p}.",
        "tanglish": "Pakkathula irukkura topic: {t}, page {p}.",
        "english": "The nearest topic is {t}, page {p}.",
    },
    "page": {
        "tamil": "புத்தகத்துல பக்கம் {p}-ல இருக்கு.",
        "tanglish": "Book-la page {p}-la irukku.",
        "english": "It is on page {p} of your book.",
    },
    "source": {
        "tamil": "Source: {s}.",
        "tanglish": "Source: {s}.",
        "english": "Source: {s}.",
    },
    "searching": {
        "tamil": "ஒரு நிமிஷம், நம்பகமான sources-ல தேடறேன்...",
        "tanglish": "Oru nimisham, trusted sources-la thedaren...",
        "english": "One moment, searching trusted sources...",
    },
    "refuse_personal": {
        "tamil": "மன்னிக்கவும், இதைப் பத்தி என்னால சொல்ல முடியாது. படிப்பு சம்பந்தமா ஏதாவது கேளுங்க.",
        "tanglish": "Sorry, idhai pathi ennala solla mudiyadhu. Study sambandhama kelunga.",
        "english": "Sorry, I can't help with that. Ask me something about your studies.",
    },
    "refuse_cheating": {
        "tamil": "Exam answers-ஐ நான் கொடுக்க மாட்டேன், ஆனா நீயே கண்டுபிடிக்க உதவுறேன்.",
        "tanglish": "Exam answers-a naan thara maatten, aana neeye kandupidikka help panren.",
        "english": "I won't give exam answers, but I'll help you work it out yourself.",
    },
    "try_again": {
        "tamil": "இப்போ என்னால பதில் சொல்ல முடியல. கொஞ்ச நேரம் கழிச்சு மறுபடி கேளு.",
        "tanglish": "Ippo ennala bathil solla mudiyala. Konjam neram kazhichu marupadi kelu.",
        "english": "I couldn't answer just now. Please ask again in a moment.",
    },
    "step_check": {"tamil": "புரிஞ்சுதா?", "tanglish": "Purinjudha?", "english": "Got it?"},
}


_EXTRA_FILE = Path(__file__).with_name("lines_extra.json")
_extra_cache: Optional[dict] = None


def _extra() -> dict:
    """Fixed lines in Hindi, Telugu, Malayalam and Kannada (generated from the English ones by
    scripts/gen_i18n.py --lines, committed as data)."""
    global _extra_cache
    if _extra_cache is None:
        try:
            _extra_cache = json.loads(_EXTRA_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _extra_cache = {}
    return _extra_cache


def line(key: str, talk: str, **kw) -> str:
    t = LINES[key].get(talk) or (_extra().get(talk) or {}).get(key) or \
        (LINES[key]["english"] if talk not in ("tamil", "tanglish") else LINES[key]["tamil"])
    for k, v in kw.items():
        t = t.replace("{" + k + "}", "" if v is None else str(v))
    return t


class LLMClient(Protocol):
    def complete(self, messages: list[dict], *, max_tokens: int = 600, json_mode: bool = False) -> str: ...
    def stream(self, messages: list[dict], *, max_tokens: int = 600) -> Iterator[str]: ...


class SharedLLM:
    """The shared client in app/book/llm.py (Sarvam first, Gemini fallback)."""

    def complete(self, messages, *, max_tokens=600, json_mode=False):
        from ..book import llm
        return llm.complete(messages, json_mode=json_mode, max_tokens=max_tokens,
                            temperature=0.2, timeout=20.0).text

    def stream(self, messages, *, max_tokens=600):
        from ..book import llm
        for _provider, piece in llm.stream(messages, max_tokens=max_tokens, temperature=0.2,
                                           timeout=20.0):
            yield piece


def _p(profile: Any, name: str, alt: str = "") -> Any:
    if isinstance(profile, dict):
        return profile.get(name, profile.get(alt) if alt else None)
    return getattr(profile, name, getattr(profile, alt, None) if alt else None)


# Answers the owner never allows. Checked on MODEL OUTPUT only (never to read student speech).
BANNED = ("i don't know", "i do not know", "i'm not sure", "i am not sure", "naan theriyaadhu",
          "enakku theriyala", "enakku theriyaadhu", "not in my book", "ask your teacher",
          "எனக்குத் தெரியாது", "எனக்கு தெரியாது", "எனக்குத் தெரியல", "எனக்கு தெரியல",
          "நான் தெரியாது", "டீச்சர் கிட்ட கேளு", "டீச்சரிடம் கேளுங்கள்")


def banned(text: str) -> bool:
    low = " ".join(text.lower().replace("\u2019", "'").split())
    return any(b in low for b in BANNED)


def _first_sentence(text: str) -> str:
    t = " ".join(text.split())
    # pack docs start with the topic title ("Acid rain. ..."): skip a short leading title
    parts = re.split(r"(?<=[.!?])\s+", t)
    if len(parts) > 1 and len(parts[0].split()) <= 4:
        parts = parts[1:]
    return parts[0][:300] if parts else t[:300]


def _clean_id(value: Any) -> str:
    """Models sometimes echo the label: "[source id: c8-3.8-i3]" -> "c8-3.8-i3"."""
    v = str(value or "").strip().strip("[]").strip()
    if v.lower().startswith("source id:"):
        v = v.split(":", 1)[1].strip()
    return v


def parse_objects(raw: str) -> list[dict]:
    """Every JSON object on a line (models sometimes put two on one line, or add commas)."""
    dec = json.JSONDecoder()
    out: list[dict] = []
    i, n = 0, len(raw)
    while i < n:
        j = raw.find("{", i)
        if j < 0:
            break
        try:
            obj, end = dec.raw_decode(raw, j)
        except json.JSONDecodeError:
            i = j + 1
            continue
        if isinstance(obj, dict):
            out.append(obj)
        i = end
    return out


def parse_line(raw: str) -> Optional[dict]:
    objs = parse_objects(raw)
    return objs[0] if objs else None


def _lines(pieces: Iterator[str]) -> Iterator[str]:
    buf = ""
    for piece in pieces:
        buf += piece
        while "\n" in buf:
            ln, buf = buf.split("\n", 1)
            yield ln
    if buf.strip():
        yield buf


class _Run:
    """The parsed, verified result of one generation."""

    def __init__(self) -> None:
        self.status = "ok"
        self.sentences: list[Sentence] = []   # every sentence, verified or not
        self.steps: dict[int, list[Sentence]] = {}
        self.check: Optional[str] = None
        self.card: Optional[dict] = None
        self.failed_claims: list[str] = []
        self.raw: list[str] = []

    @property
    def verified(self) -> list[Sentence]:
        return [s for s in self.sentences if s.verified]


class Grounding:
    def __init__(self, mode: str, sources: list[Source], *, nearest: Optional[TopicRef] = None,
                 other_class: Optional[int] = None, topic: Optional[dict] = None,
                 idea_id: Optional[str] = None) -> None:
        self.mode = mode          # book | idea | other_class | web | general
        self.sources = sources
        self.nearest = nearest
        self.other_class = other_class
        self.topic = topic
        self.idea_id = idea_id


class Ladder:
    def __init__(self, profile: Any, retriever: Optional[Retriever] = None,
                 llm: Optional[LLMClient] = None, progress: Any = None, *,
                 research: Optional[Callable[..., list[Source]]] = None,
                 uncovered_log: Optional[Path] = None, research_budget_s: float = 3.0) -> None:
        self.profile = profile
        self.klass = _p(profile, "klass", "class")
        self.medium = _p(profile, "medium")
        talk = _p(profile, "talk_language")
        from ..voice import languages
        self.talk = talk if talk in languages.CHOICES else "tamil"
        self.retriever = retriever or BookRetriever()
        self.llm = llm or SharedLLM()
        self.progress = progress
        self._research = research
        self.uncovered_log = uncovered_log
        self.research_budget_s = research_budget_s
        self.reset()

    # ---- public ---------------------------------------------------------------------------
    def reset(self) -> None:
        self.level = 0
        self.question: Optional[str] = None
        self.idea: Optional[tuple[str, str]] = None
        self.grounding: Optional[Grounding] = None
        self.current: Optional[Explanation] = None
        self._step = 0

    def start(self, question: Optional[str] = None, *, idea: Optional[tuple[str, str]] = None,
              level: int = 1) -> Explanation:
        return _final(self.stream_start(question, idea=idea, level=level))

    def simpler(self) -> Explanation:
        return _final(self.stream_simpler())

    def stream_start(self, question: Optional[str] = None, *,
                     idea: Optional[tuple[str, str]] = None, level: int = 1) -> Iterator[dict]:
        """level: where to begin (1 = book; a later explanation may start where this student
        understood best before)."""
        self.reset()
        self.question, self.idea = (question or "").strip(), idea
        self.level = min(4, max(1, int(level or 1)))
        yield from self._explain()

    def stream_simpler(self) -> Iterator[dict]:
        if self.level == 0:
            raise RuntimeError("start() first")
        self.level = min(4, self.level + 1)
        self._step = 0
        yield from self._explain()

    def check_answer(self, transcript: str) -> CheckResult:
        cur = self.current
        if cur is None or not cur.check_question or not self.grounding:
            return CheckResult(understood=False, level=max(1, self.level))
        understood, evidence = False, None
        text = " ".join((transcript or "").split())
        if text:
            try:
                reply = self.llm.complete(prompts.check(cur.check_question, text,
                                                        self.grounding.sources),
                                          max_tokens=200, json_mode=True)
                from ..book.llm import parse_json
                obj = parse_json(reply)
                ev = str(obj.get("evidence") or "").strip() if isinstance(obj, dict) else ""
                if isinstance(obj, dict) and obj.get("understood") is True and ev and \
                        fuzz.partial_ratio(ev.lower(), text.lower()) >= 85:
                    understood, evidence = True, ev
            except Exception:  # noqa: BLE001 - an unscored answer is a miss, never a crash
                understood = False
        self._remember_level(cur, understood)
        if understood:
            self.level = max(1, self.level - 1)
            return CheckResult(understood=True, evidence=evidence, level=self.level)
        nxt = self.simpler()
        return CheckResult(understood=False, level=self.level, next=nxt)

    def _remember_level(self, cur: Explanation, understood: bool) -> None:
        pid = _p(self.profile, "id")
        fn = getattr(self.progress, "record_ladder_level", None)
        if pid is None or fn is None:
            return
        key = cur.check_idea or (cur.citations[0].topic_id if cur.citations and cur.citations[0].topic_id
                                 else " ".join((self.question or "").lower().split())[:120])
        try:
            fn(pid, key or "-", cur.level, understood)
        except Exception:  # noqa: BLE001 - memory is a nicety, never a failure
            pass

    def step_reply(self, understood: bool) -> Optional[Step]:
        """Level 3/4: yes -> the next step (None when done: ask check_question); no -> THAT step
        said a different way (verified like everything else)."""
        cur = self.current
        if cur is None or not cur.steps:
            return None
        if understood:
            self._step += 1
            return cur.steps[self._step] if self._step < len(cur.steps) else None
        step = cur.steps[min(self._step, len(cur.steps) - 1)]
        g = self.grounding
        msgs = prompts.build(3, self.question or "", self.talk, self.klass, g.sources,
                             mode=g.mode, need_check=False, one_step=" ".join(step.sentences))
        run = self._generate(msgs, g, stream=False)
        said = [s.text for s in run.verified]
        if not said:
            return step
        return Step(index=step.index, sentences=said, check=line("step_check", self.talk),
                    about=step.about)

    # ---- grounding ------------------------------------------------------------------------
    def _resolve(self, t: dict[str, float]) -> Iterator[dict]:
        """Pick the grounding for this doubt; may yield a 'searching' status event."""
        if self.idea:
            topic_id, idea_id = self.idea
            topic = self.retriever.topic(topic_id)
            srcs = self.retriever.idea_sources(topic_id, idea_id)
            if not self.question and srcs:
                self.question = srcs[0].text.split(". ")[0]
            self.grounding = Grounding("idea", srcs, topic=topic, idea_id=idea_id,
                                       nearest=topic_ref(topic))
            return
        t0 = time.perf_counter()
        own, confident = self.retriever.search(self.question, klass=self.klass, medium=self.medium)
        t["retrieval"] = round((time.perf_counter() - t0) * 1000, 1)
        nearest_topic = self.retriever.topic_for(own[0]) if own else None
        if confident:
            self.grounding = Grounding("book", own, topic=nearest_topic, nearest=topic_ref(nearest_topic))
            return
        self.grounding = Grounding("pending", [], nearest=topic_ref(nearest_topic))
        refusal = self._safety()
        if refusal:
            self.grounding = Grounding("refused:" + refusal, [], nearest=topic_ref(nearest_topic))
            return
        self._fallback(nearest_topic)
        if self.grounding.mode == "pending":
            yield {"type": "status", "state": "searching", "phrase": "searching_sources",
                   "text": line("searching", self.talk)}
            self._web_or_last_resort(nearest_topic)

    def _fallback(self, nearest_topic: Optional[dict]) -> None:
        """(b) another class's book in our index."""
        anyc, conf = self.retriever.search(self.question, klass=None, medium=self.medium)
        other = [s for s in anyc if s.klass is not None and s.klass != self.klass]
        if conf and other and anyc[0].klass != self.klass:
            n = other[0].klass
            self.grounding = Grounding("other_class", [s for s in other if s.klass == n],
                                       other_class=n, nearest=topic_ref(nearest_topic),
                                       topic=self.retriever.topic_for(other[0]))

    def _web_or_last_resort(self, nearest_topic: Optional[dict]) -> None:
        passages: list[Source] = []
        fn = self._research
        if fn is None:
            from .research import research as fn
        from ..security.sanitize import strip_pii
        question = strip_pii(self.question or "")  # no phone numbers, emails or links go out
        # Research only if it is fast: past the budget we answer from general knowledge now and
        # let the search finish in the background (its result is cached for the next time).
        pool = ThreadPoolExecutor(max_workers=1)
        from .. import provider
        fut = provider.submit(pool, fn, question, llm=self.llm)  # keeps the request's provider
        try:
            passages = fut.result(timeout=self.research_budget_s) or []
        except Exception:  # noqa: BLE001 - timeout or failure: still help, from tier 4
            passages = []
        finally:
            pool.shutdown(wait=False)
        if passages:
            self.grounding = Grounding("web", passages, nearest=topic_ref(nearest_topic))
        else:
            self.grounding = Grounding("general", [], nearest=topic_ref(nearest_topic))
            self._log_uncovered()

    def _safety(self) -> Optional[str]:
        """Topic filter on the QUESTION before any search (LLM classification, no word lists)."""
        try:
            from ..book.llm import parse_json
            obj = parse_json(self.llm.complete(prompts.safety(self.question), max_tokens=40,
                                               json_mode=True))
            status = obj.get("status") if isinstance(obj, dict) else None
        except Exception:  # noqa: BLE001
            status = None
        return status if status in REFUSALS else None

    def _log_uncovered(self) -> None:
        if os.environ.get("KT_NO_USAGE_LOG") == "1" and self.uncovered_log is None:
            return
        path = self.uncovered_log or (ROOT / "logs" / "uncovered_questions.jsonl")
        rec = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "question": " ".join((self.question or "").lower().split())[:300],
               "class": self.klass}  # no name, no profile id
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def _prereq_sources(self) -> tuple[list[Source], Optional[str]]:
        """Level 4: the weakest prerequisite's ideas (lower classes allowed)."""
        g = self.grounding
        if not g or not g.topic:
            return [], None
        cands = []
        for pid in prerequisite_ids(g.topic):
            t = self.retriever.topic(pid)
            if not t:
                continue
            score = 0.0
            if self.progress is not None and _p(self.profile, "id") is not None:
                rows = self.progress.mastery_for(_p(self.profile, "id"), topic_id=t.get("id"))
                score = sum(r["score"] for r in rows) / len(rows) if rows else 0.0
            cands.append((score, t))
        if not cands:
            return [], None
        cands.sort(key=lambda x: x[0])
        weakest = cands[0][1]
        return self.retriever.idea_sources(str(weakest.get("id"))), str(weakest.get("id"))

    # ---- generation -----------------------------------------------------------------------
    def _verify(self, obj: dict, g: Grounding) -> Optional[Sentence]:
        text = " ".join(str(obj.get("text") or "").split())
        if not text:
            return None
        kind = obj.get("k") or "science"
        by_id = {s.id: s for s in g.sources}
        raw_claims = obj.get("claims") if isinstance(obj.get("claims"), list) else []
        cl = [C.check_claim(Claim(text=str(c.get("c") or ""), chunk_id=_clean_id(c.get("id"))), by_id)
              for c in raw_claims if isinstance(c, dict) and c.get("c")]
        if g.mode == "general":
            # nothing to check against here: no numbers and never a "don't know" line; the light
            # second check (_light_check) runs on the whole answer before anything is spoken
            return Sentence(text=text, kind="say",
                            verified=not _DIGIT.search(text) and not banned(text))
        if kind == "example" and not cl:
            return Sentence(text=text, kind="example",
                            verified=C.numbers_in_sources(text, g.sources))
        ok = bool(cl) and all(c.supported for c in cl)
        return Sentence(text=text, kind="science", claims=cl, verified=ok)

    def _generate(self, msgs: list[dict], g: Grounding, *, stream: bool) -> _Run:
        run = _Run()
        for _ in self._gen(msgs, g, run, stream=stream):
            pass
        return run

    def _gen(self, msgs: list[dict], g: Grounding, run: _Run, *, stream: bool) -> Iterator[Sentence]:
        """Read the model's lines as they arrive; yield each sentence the moment it is verified."""
        for attempt in range(2):
            try:
                pieces = self.llm.stream(msgs, max_tokens=700) if stream and attempt == 0 else \
                    iter([self.llm.complete(msgs, max_tokens=700)])
                for raw in _lines(pieces):
                    run.raw.append(raw)
                    for obj in parse_objects(raw):
                        if (yield from self._take(obj, g, run)):
                            return
                return
            except Exception as exc:  # noqa: BLE001 - a timeout, a dropped stream or no model: never a 500
                log.warning("explain generation failed (attempt %d): %s: %s", attempt + 1,
                            type(exc).__name__, str(exc)[:200])
                if run.sentences:  # what was already verified and spoken stands
                    return
        run.status = "unavailable"

    def _take(self, obj: dict, g: Grounding, run: _Run) -> Iterator[Sentence]:
        """Handle one parsed object (a generator); its return value True means stop reading."""
        t = obj.get("t")
        if t == "status":
            run.status = str(obj.get("v") or "ok")
            return run.status not in ("ok", "hint")
        if t == "s":
            s = self._verify(obj, g)
            if s is None:
                return False
            run.sentences.append(s)
            try:
                step = int(obj.get("step") or 0)
            except (TypeError, ValueError):
                step = 0
            if step:
                s.step = step
                run.steps.setdefault(step, []).append(s)
            run.failed_claims += [c.text for c in s.claims if not c.supported]
            if s.kind == "science" and not s.claims:
                run.failed_claims.append(s.text)
            if s.verified:
                yield s
        elif t == "check" and obj.get("text"):
            run.check = " ".join(str(obj["text"]).split())[:300]
        elif t == "card":
            run.card = obj
        return False

    def _explain(self) -> Iterator[dict]:
        t: dict[str, float] = {}
        t0 = time.perf_counter()
        if self.grounding is None:
            yield from self._resolve(t)
        g = self.grounding
        exp = Explanation(level=self.level, level_name=LEVEL_NAMES[self.level],
                          question=self.question or "", nearest_topic=g.nearest)
        spoken: list[Sentence] = []
        events: list[dict] = []
        first: dict[str, float] = {}

        def say(s: Sentence, cites: Optional[list[Citation]] = None) -> dict:
            s = self._guarded(s)
            spoken.append(s)
            if "first_sentence" not in first:
                first["first_sentence"] = round((time.perf_counter() - t0) * 1000, 1)
            return {"type": "sentence", "index": len(spoken) - 1, "text": s.text, "kind": s.kind,
                    "step": s.step, "citations": [c.model_dump() for c in (cites or [])]}

        # refusals decided before generation
        if g.mode.startswith("refused:"):
            exp.refusal = g.mode.split(":", 1)[1]
            if exp.refusal != "distress":  # distress: the brain speaks the Tele-MANAS lines
                key = "refuse_cheating" if exp.refusal == "cheating" else "refuse_personal"
                yield say(Sentence(text=line(key, self.talk), kind="say", verified=True))
            yield from self._finish(exp, spoken, t, t0, first)
            return

        label = self._label(g)
        if label:
            yield say(Sentence(text=label, kind="say", verified=True))
        exp.honest_refusal = g.mode in ("other_class", "web", "general")
        exp.other_class = g.other_class
        exp.out_of_class_answer = g.mode == "other_class"
        exp.web_answer = g.mode == "web"
        exp.general_knowledge = exp.unconfirmed = g.mode == "general"

        prereq, prereq_id = (self._prereq_sources() if self.level == 4 else ([], None))
        probe = probe_for(g.topic, g.idea_id) if g.mode == "idea" else None
        msgs = prompts.build(self.level, self.question or "", self.talk, self.klass, g.sources,
                             prereq=prereq, mode=g.mode, need_check=probe is None)
        srcs_for_check = Grounding(g.mode, g.sources + prereq, topic=g.topic, idea_id=g.idea_id)
        run = _Run()
        if g.mode == "general":
            # tier 4: generate whole, light second check, at most one regeneration, then speak
            run = self._general(msgs, srcs_for_check, prereq, exp)
            for s in run.verified:
                yield say(s)
        else:
            for s in self._gen(msgs, srcs_for_check, run, stream=True):
                yield say(s, self._cites([s], srcs_for_check))

        if run.status == "unavailable":
            # the model could not answer twice: a calm line on a normal card, logged above
            exp.unavailable = True
            yield say(Sentence(text=line("try_again", self.talk), kind="say", verified=True))
            exp.verified = True
            exp.card = AnswerCard(title=(self.question or "")[:60] or "-", short_answer=line("try_again", self.talk),
                                  level=exp.level, language=self.talk, verified=True, from_model=False)
            yield {"type": "card", "card": exp.card.model_dump()}
            yield from self._finish(exp, spoken, t, t0, first)
            return
        if run.status in REFUSALS:
            exp.refusal = run.status
            if run.status != "distress":
                key = "refuse_cheating" if run.status == "cheating" else "refuse_personal"
                yield say(Sentence(text=line(key, self.talk), kind="say", verified=True))
            yield from self._finish(exp, spoken, t, t0, first)
            return
        if run.status == "not_in_sources" and g.mode in ("book", "idea"):
            # the model says the chunks do not answer it: walk down the source order once
            self.grounding = Grounding("pending", [], nearest=g.nearest)
            refusal = self._safety()
            if refusal:
                self.grounding = Grounding("refused:" + refusal, [], nearest=g.nearest)
            else:
                self._fallback(g.topic)
                if self.grounding.mode == "pending":
                    yield {"type": "status", "state": "searching", "phrase": "searching_sources",
                           "text": line("searching", self.talk)}
                    self._web_or_last_resort(g.topic)
            yield from self._explain_again(t0)
            return
        exp.hint_only = run.status == "hint"

        final_run = run
        has_content = any(s.kind in ("science", "say") and s.verified for s in run.sentences)
        if run.failed_claims and not has_content and g.mode != "general":
            # Nothing verified was spoken yet: regenerate once with the unsupported claims named.
            # When verified sentences were already spoken, failed ones are simply skipped:
            # nothing unverified is ever said.
            exp.regenerated = True
            msgs2 = prompts.build(self.level, self.question or "", self.talk, self.klass,
                                  g.sources, prereq=prereq, mode=g.mode,
                                  need_check=probe is None, forbid=run.failed_claims)
            run2 = _Run()
            for s in self._gen(msgs2, srcs_for_check, run2, stream=False):
                yield say(s, self._cites([s], srcs_for_check))
            final_run = run2
        content = [s for s in final_run.sentences if s.verified]
        exp.raw = [chr(10).join(r.raw) for r in ({id(run): run, id(final_run): final_run}).values()]
        exp.dropped = [s for r in ({id(run): run, id(final_run): final_run}).values()
                       for s in r.sentences if not s.verified]
        exp.claims_total = sum(len(s.claims) for s in final_run.sentences)
        exp.claims_supported = sum(c.supported for s in final_run.sentences for c in s.claims)
        exp.verified = all(s.verified for s in spoken)

        if not content and g.mode in ("book", "idea", "other_class") and g.sources:
            # Never "I don't know": say the book's own sentence (it is the source itself).
            top = g.sources[0]
            book_line = _first_sentence(top.text)
            yield say(Sentence(text=book_line, kind="science", verified=True,
                               claims=[Claim(text=book_line, chunk_id=top.id, supported=True,
                                             score=1.0)]), self._cites_src([top]))
            content = [spoken[-1]]
            if top.page and g.mode != "other_class":
                yield say(Sentence(text=line("page", self.talk, p=top.page), kind="say",
                                   verified=True))
        elif not content and g.mode == "general":
            n = g.nearest
            if n is not None:
                title = (n.title_ta if self.talk != "english" and n.title_ta else n.title_en)
                yield say(Sentence(text=line("related", self.talk, t=title or n.topic_id,
                                             p=n.page or "-"), kind="say", verified=True))
        if g.mode == "web":
            names = []
            for c in self._cites(content, srcs_for_check):
                if c.source and c.source not in names:
                    names.append(c.source)
            if names:
                yield say(Sentence(text=line("source", self.talk, s=", ".join(names[:2])),
                                   kind="say", verified=True))
        exp.citations = self._cites(content, srcs_for_check)
        exp.steps = self._steps(final_run, prereq_id) if self.level >= 3 else []
        exp.check_question = self._guard_text(probe or final_run.check)
        exp.check_idea = g.idea_id if probe else None
        exp.card = self._card(exp, final_run, content, srcs_for_check)
        yield {"type": "card", "card": exp.card.model_dump()}
        yield from self._finish(exp, spoken, t, t0, first)

    # ---- output safety and the card ---------------------------------------------------------
    def _guard_text(self, text: Optional[str]) -> Optional[str]:
        if not text:
            return text
        from ..security.leakguard import get_guard
        out, _res = get_guard().filter(text, self.talk)
        return self._own_script(out)

    def _own_script(self, text: str) -> str:
        """Only the student's language and Latin letters: a word in any other script (a stray Tamil
        word in a Tanglish reply, a glitch glyph) is dropped; Tamil keeps its own script."""
        from ..voice import languages
        if not text:
            return text
        allowed = languages.SCRIPTS.get(self.talk)
        banned = [rng for name, rng in languages.SCRIPTS.items() if rng != allowed]
        banned.append((0x0980, 0x0B7F))  # Bengali, Gurmukhi, Gujarati, Oriya: never anyone's choice here
        banned.append((0x0D80, 0x0FFF))

        def foreign(word: str) -> bool:
            return any(lo <= ord(ch) <= hi for ch in word for lo, hi in banned)

        kept = [w for w in text.split() if not foreign(w)]
        return " ".join(kept) if kept else text

    def _guarded(self, s: Sentence) -> Sentence:
        from ..security.leakguard import get_guard
        out, res = get_guard().filter(s.text, self.talk)
        if not res.ok:
            return s.model_copy(update={"text": self._own_script(out), "kind": "say", "claims": []})
        clean = self._own_script(s.text)
        return s if clean == s.text else s.model_copy(update={"text": clean})

    def _card(self, exp: Explanation, run: _Run, content: list[Sentence], g: Grounding) -> AnswerCard:
        content = [self._guarded(s) for s in content]
        science = [s.text for s in content if s.kind == "science"]
        examples = [s.text for s in content if s.kind == "example"]
        general = [s.text for s in content if s.kind == "say"]  # last-resort or guarded lines
        main = science or general
        if exp.steps:
            steps = [self._guard_text(" ".join(st.sentences)) or "" for st in exp.steps]
        else:
            steps = main[2:] if len(main) > 2 else []
        sources = []
        for c in exp.citations:
            if c.url:
                from urllib.parse import urlsplit
                sources.append(CardSource(kind="web", title=c.title or c.source, url=c.url,
                                          host=urlsplit(c.url).hostname, chunk_id=c.chunk_id))
            else:
                sources.append(CardSource(kind="book", page=c.page, chunk_id=c.chunk_id,
                                          topic_id=c.topic_id))
        title = None
        model_title = None
        if g.topic and g.mode in ("book", "idea", "other_class"):
            title = g.topic.get("title_ta") if self.talk == "tamil" and g.topic.get("title_ta")                 else g.topic.get("title_en")
        key_terms: list[KeyTerm] = []
        remember = None
        from_model = False
        raw = run.card if isinstance(run.card, dict) else None
        if raw is not None:
            try:
                line_ = _CardLine.model_validate(raw)
            except ValidationError:
                line_ = None
            if line_ is not None:
                from_model = True
                model_title = self._guard_text(" ".join(line_.title.split())[:60]) or None
                # the concept the question is about beats a generic section name such as "Introduction"
                title = model_title or title
                corpus = " ".join(x.text.lower() for x in g.sources)
                for kt in line_.key_terms[:4]:
                    if kt.en.lower() in corpus:  # exam terms must be the book's own words
                        key_terms.append(KeyTerm(en=kt.en, ta=kt.ta))
                by_id = {x.id: x for x in g.sources}
                cl = [C.check_claim(Claim(text=c.c, chunk_id=c.id), by_id) for c in line_.remember_claims]
                if line_.remember and cl and all(c.supported for c in cl):
                    remember = self._guard_text(line_.remember)
        if remember is None and science:
            remember = science[-1] if len(science) > 1 else None
        label = "உதாரணம்" if self.talk == "tamil" else "Udhaaranam" if self.talk == "tanglish" else "Example"
        from ..book.structure import INTRO_RE
        if title and INTRO_RE.match(title.strip()) and not model_title:
            title = None
        return AnswerCard(
            title=title or (self.question or "")[:60] or "-",
            short_answer=" ".join(main[:2]), steps=steps,
            example=CardExample(label=label, text=examples[0]) if examples else None,
            key_terms=key_terms, remember_line=remember, check_question=exp.check_question,
            sources=sources, level=exp.level, language=self.talk, verified=exp.verified,
            from_model=from_model, chip=self._chip(g), figures=self._figures(sources, g))

    def _figures(self, sources: list, g: Grounding) -> list[dict]:
        """The book's own figures on the pages the card cites (built locally; else none)."""
        try:
            from ..book.figures import card_figures
        except ImportError:
            return []
        by_id = {x.id: x for x in g.sources}
        wanted = []
        for c in sources:
            if getattr(c, "kind", None) == "book" and getattr(c, "page", None):
                src = by_id.get(getattr(c, "chunk_id", None))
                wanted.append((getattr(src, "klass", None) or self.klass, getattr(src, "medium", None)
                               or ("ta" if self.medium == "tamil" else "en"), c.page))
        return card_figures(wanted)

    def _chip(self, g: Grounding) -> Optional[str]:
        if g.mode == "general":
            return line("chip_general", self.talk)
        if g.mode == "web":
            return line("chip_web", self.talk)
        if g.mode == "other_class":
            return line("chip_other_class", self.talk, n=g.other_class)
        return None

    def _explain_again(self, t0: float) -> Iterator[dict]:
        yield from self._explain()

    def _finish(self, exp: Explanation, spoken: list[Sentence], t: dict, t0: float,
                first: dict) -> Iterator[dict]:
        exp.sentences = [s.text for s in spoken]
        exp.detail = spoken
        exp.timings_ms = {**t, **first, "total": round((time.perf_counter() - t0) * 1000, 1)}
        self.current = exp
        yield {"type": "final", "explanation": exp}

    def _label(self, g: Grounding) -> Optional[str]:
        if g.mode == "other_class":
            return line("other_class", self.talk, k=self.klass, n=g.other_class)
        if g.mode == "web":
            return line("web", self.talk)
        return None  # general knowledge (tier 4): no spoken disclaimer, only the card chip

    def _cites_src(self, srcs: list[Source]) -> list[Citation]:
        return [Citation(page=x.page, chunk_id=x.id, topic_id=x.topic_id, source=x.source_name,
                         url=x.url, title=x.title) for x in srcs]

    def _general(self, msgs: list[dict], g: Grounding, prereq: list[Source],
                 exp: Explanation) -> _Run:
        run = self._generate(msgs, g, stream=False)
        bad = self._light_check(run)
        if bad or not run.verified:
            exp.regenerated = True
            forbid = [s.text for s in run.sentences if not s.verified or s.text in bad]
            msgs2 = prompts.build(self.level, self.question or "", self.talk, self.klass, [],
                                  prereq=prereq, mode="general", forbid=forbid or None)
            run2 = self._generate(msgs2, g, stream=False)
            bad2 = self._light_check(run2)
            for s in run2.sentences:
                if s.text in bad2:
                    s.verified = False
            run = run2
        return run

    def _light_check(self, run: _Run) -> set[str]:
        """Tier 4 second look: sentences that are wrong, unsafe or off the question."""
        said = [s.text for s in run.sentences if s.verified]
        if not said:
            return set()
        try:
            from ..book.llm import parse_json
            obj = parse_json(self.llm.complete(prompts.light_check(self.question or "", said),
                                               max_tokens=60, json_mode=True))
            idx = obj.get("bad") if isinstance(obj, dict) else None
            return {said[i] for i in idx or [] if isinstance(i, int) and 0 <= i < len(said)}
        except Exception:  # noqa: BLE001 - the check failing must not silence the answer
            return set()

    def _cites(self, sentences: list[Sentence], g: Grounding) -> list[Citation]:
        by_id = {s.id: s for s in g.sources}
        out: list[Citation] = []
        seen: set[str] = set()
        for s in sentences:
            for c in s.claims:
                src = by_id.get(c.chunk_id)
                if not c.supported or src is None or src.id in seen:
                    continue
                seen.add(src.id)
                out.append(Citation(page=src.page, chunk_id=src.id, topic_id=src.topic_id,
                                    source=src.source_name, url=src.url, title=src.title))
        return out

    def _steps(self, run: _Run, prereq_id: Optional[str]) -> list[Step]:
        steps = []
        for n in sorted(run.steps)[:4]:
            said = [s.text for s in run.steps[n] if s.verified]
            if said:
                steps.append(Step(index=len(steps) + 1, sentences=said,
                                  check=line("step_check", self.talk),
                                  about=prereq_id if (prereq_id and n <= 2) else None))
        return steps


def _final(events: Iterator[dict]) -> Explanation:
    exp = None
    for ev in events:
        if ev["type"] == "final":
            exp = ev["explanation"]
    assert exp is not None
    return exp
