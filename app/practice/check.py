"""Checking a book exercise answer like a friend would (POST /api/exercises/check).

The textbooks print no answer key, so the language model judges the answer against the book's
own text: the unit's text for the sections that teach this exercise, and the packs' key ideas
with their evidence quotes. A verdict ("right" or "wrong") is kept only when the model quotes a
phrase that really is in those sources; anything else is "unsure", and the student then gets
the explanation without a verdict. Shapes: docs/api-practice.md.

Flow for one question (the browser keeps the try count):
    try 1 wrong            -> a kind line and a hint from the book page (never the answer), retry
    try 2 wrong            -> the explanation with an everyday example and a teach-back prompt
    right                  -> a celebration line and why (from the book, with the page)
    right after help       -> the same, plus the explanation (to make it stick)
    "help" with no answer  -> try 1: a hint; try 2: the explanation and a teach-back prompt
Wrong tries and help that reached the explanation are recorded as "missing" for the idea (it
then shows under "needs practice" and in Revise); right answers as "covered" or "partly".
Nothing is cached: every call builds its own prompt for this one student.
"""

from __future__ import annotations

import random
import re
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, Field, ValidationError
from rapidfuzz import fuzz

from ..book import exercises as ex
from ..book import llm
from . import keys as keys_mod
from ..pages.store import IST, today
from ..progress.store import ProgressStore
from ..security.leakguard import get_guard
from ..security.policy import build_messages
from ..security.sanitize import clean_text, strip_pii

TALKS = ("tanglish", "tamil", "english")
LETTERS = "abcd"
TAMIL_LETTERS = {"அ": 0, "ஆ": 1, "இ": 2, "ஈ": 3}
SOURCE_CHARS = 1500
MAX_SOURCES = 7
EVIDENCE_MIN = 85  # partial_ratio between the model's quote and a source to keep a verdict

LINES: dict[str, dict[str, Any]] = {
    "celebrate": {
        "tanglish": ["Semma! Correct-aa sonna.", "Super! Sariyaana answer.", "Semma! Nalla yosichirukka."],
        "tamil": ["செம்ம! சரியா சொன்ன.", "சூப்பர்! சரியான பதில்.", "செம்ம! நல்லா யோசிச்சிருக்க."],
        "english": ["Semma! That's right.", "Super, you got it!", "Semma! Well thought out."],
    },
    "try_again": {
        "tanglish": "Paravaillai, kitta vandhutta! Indha hint-a paaru, innoru thadava try pannu.",
        "tamil": "பரவாயில்லை, கிட்ட வந்துட்ட! இந்த hint-ஐ பாரு, இன்னொரு தடவை முயற்சி பண்ணு.",
        "english": "No worries, you're close! Look at this hint and try once more.",
    },
    "together": {
        "tanglish": "Paravaillai, serndhu paakalaam. Idhu eppadi-nu simple-aa sollren.",
        "tamil": "பரவாயில்லை, சேர்ந்து பார்க்கலாம். இது எப்படின்னு சிம்பிளா சொல்றேன்.",
        "english": "That's okay, let's work it out together. Here's how it goes.",
    },
    "help_hint": {
        "tanglish": "Sari, oru chinna hint tharen.",
        "tamil": "சரி, ஒரு சின்ன hint தரேன்.",
        "english": "Sure, here's a small hint.",
    },
    "help_explain": {
        "tanglish": "Sari, serndhu purinjukalaam.",
        "tamil": "சரி, சேர்ந்து புரிஞ்சுக்கலாம்.",
        "english": "Okay, let's understand it together.",
    },
    "unsure": {
        "tanglish": "Indha kelvikku book-la clear-aa basis illa, adhanaala naan sure-aa solla mudiyaadhu. Naan eppadi yosipen-nu sollren.",
        "tamil": "இந்த கேள்விக்கு புத்தகத்துல தெளிவான அடிப்படை இல்ல, அதனால உறுதியா சொல்ல முடியாது. நான் எப்படி யோசிப்பேன்னு சொல்றேன்.",
        "english": "I can't be sure from the book; here is how I would think.",
    },
    "teach_back": {
        "tanglish": "Ippo nee sollu: indha answer yen sari-nu un vaarthaiyila sollu.",
        "tamil": "இப்போ நீ சொல்லு: இந்த பதில் ஏன் சரின்னு உன் வார்த்தையில சொல்லு.",
        "english": "Now you tell me: in your own words, why is this the answer?",
    },
    "page_hint": {
        "tanglish": "Book page {p}-la '{t}' pathi irukkira paguthiya thirumba padi.",
        "tamil": "புத்தகம் பக்கம் {p}-ல '{t}' பத்தின பகுதியை திரும்ப படி.",
        "english": "Read the part about '{t}' on page {p} of your book again.",
    },
}

TALK_STYLE = {
    "tanglish": ("Tanglish: spoken Tamil written ONLY in English (Latin) letters, with common English "
                 "science words, like 'Indha answer sari, yenna...'. Never use Tamil script."),
    "tamil": "simple spoken Tamil in Tamil script (English science words may stay in English)",
    "english": "simple English",
}

TASK = """EXERCISE CHECK. A Tamil Nadu Class {klass} student is practising a textbook exercise with you, their study friend. It is practice with a friend, not an exam.
The textbook prints NO answer key. Judge ONLY from the SOURCES (their own textbook). Judge the MEANING of the answer: spelling, grammar, short answers and mixing Tamil and English never count against them. For a multiple-choice question the student picked one lettered option.
Reply with ONE JSON object only, no code fences:
{{"basis":"book" or "none","verdict":"right" or "wrong" or "unsure","kind_line":"<one short warm sentence reacting to their answer in the way a friend would: a cheer if right, kind and encouraging if wrong, never the answer itself>","right_option":"<letter a-d of the option the SOURCES support, or empty>","answer_words":["<up to 4 key words of the right answer>"],"evidence":"<a phrase COPIED WORD FOR WORD from one SOURCE that decides it, or empty>","evidence_id":"<the source id of that phrase>","idea_id":"<the source id of the key idea this question tests, or empty>","why":"<one short line: why the right answer is right>","hint":"<one short line that points to the idea WITHOUT giving the answer, the option letter or the answer words>","explanation":"<2 or 3 short, simple sentences explaining the answer>","example":"<one everyday example from a Tamil Nadu child's life (kitchen, cricket, bus, market, rain) that adds no new science fact>"}}
Rules:
- basis "none" when the SOURCES do not let you decide; then verdict MUST be "unsure". Never guess.
- why, hint, explanation, example and kind_line are in {talk}. Keep each line short and kind. Never say "da" or "di".{known}
- A SOURCE id is written as "[source id: ...]" inside its DATA block; never use the fence id."""


class CheckBody(BaseModel):
    unit_no: int = Field(ge=1, le=40)
    part_no: int = Field(ge=1, le=20)
    q_no: int = Field(ge=1, le=99)
    answer: str = Field(default="", max_length=500)
    try_no: int = Field(default=1, ge=1, le=2)
    asked_help: bool = False


class _ModelReply(BaseModel):
    """The model's reply, validated like a tool call. Unknown keys are ignored."""
    basis: str = Field(default="none", max_length=10)
    verdict: str = Field(default="unsure", max_length=10)
    right_option: str = Field(default="", max_length=3)
    answer_words: list[str] = Field(default_factory=list, max_length=8)
    evidence: str = Field(default="", max_length=600)
    evidence_id: str = Field(default="", max_length=80)
    idea_id: str = Field(default="", max_length=80)
    why: str = Field(default="", max_length=600)
    kind_line: str = Field(default="", max_length=300)
    hint: str = Field(default="", max_length=600)
    explanation: str = Field(default="", max_length=1500)
    example: str = Field(default="", max_length=600)


@dataclass
class Src:
    id: str
    text: str
    page: Optional[int]
    topic_id: Optional[str] = None
    idea: bool = False


@dataclass
class Question:
    unit_no: int
    part_no: int
    q_no: int
    kind: str
    text: str
    options: list[str]
    page: Optional[int]
    part_title: str = ""
    book_id: str = ""


@dataclass
class Context:
    sources: list[Src] = field(default_factory=list)
    topics: dict[str, str] = field(default_factory=dict)       # topic id -> English title
    ideas: dict[str, tuple[str, str]] = field(default_factory=dict)  # idea id -> (topic id, text)


class NotFound(LookupError):
    pass


def talk_of(profile: Any) -> str:
    t = str(getattr(profile, "talk_language", "") or "").lower()
    return t if t in TALKS else "tanglish"


def medium_of(profile: Any) -> str:
    return "ta" if getattr(profile, "medium", "") == "tamil" else "en"


def line(key: str, talk: str, **kw: Any) -> str:
    value = LINES[key].get(talk) or LINES[key]["tanglish"]
    if isinstance(value, list):
        value = random.choice(value)
    for k, v in kw.items():
        value = value.replace("{" + k + "}", "" if v is None else str(v))
    return value


# ---- the question and the book around it --------------------------------------------------------
def load_question(folder: Path, klass: int, medium: str, unit_no: int, part_no: int, q_no: int) -> Question:
    books = ex.load_books(klass, medium, folder) or ex.load_books(klass, "en", folder)
    found = ex.part_questions(books, unit_no, part_no) if books else None
    if not found:
        raise NotFound("part")
    q = next((x for x in found["questions"] if x["q_no"] == q_no), None)
    if q is None:
        raise NotFound("question")
    options = list(q["options"] or found.get("options") or [])
    if not options and found["kind"] == "true_false":
        options = ["True", "False"]
    book_id = next((b["book_id"] for b in books if ex.part_questions([b], unit_no, part_no)), "")
    return Question(unit_no, found["part_no"], q_no, found["kind"], q["question"], options, q.get("page"),
                    found["title"], book_id)


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFC", str(text or "")).lower()
    return " ".join(re.sub(r"[^\w\s]", " ", text).split())


def option_index(answer: str, options: list[str]) -> Optional[int]:
    """Which option the student means: a letter ("b", "(b)", "b)"), a Tamil letter, or the
    option's own words. None when it is not one of them."""
    a = answer.strip().lower().strip("().: ")
    if not options:
        return None
    if len(a) == 1 and a in LETTERS[:len(options)]:
        return LETTERS.index(a)
    if a in TAMIL_LETTERS and TAMIL_LETTERS[a] < len(options):
        return TAMIL_LETTERS[a]
    m = re.match(r"^\(?([a-d])\)?[.)]?\s+(.*)$", a)
    if m and LETTERS.index(m.group(1)) < len(options) and \
            _norm(m.group(2)) == _norm(options[LETTERS.index(m.group(1))]):
        return LETTERS.index(m.group(1))  # "d) SI": the letter and its own words
    na = _norm(answer)
    for i, o in enumerate(options):
        if na and na == _norm(o):
            return i
    return None


def _pack_ideas(data_dir: Path, klass: int, q: Question) -> list[dict]:
    match = {"class": klass, "unit_no": q.unit_no, "part_no": q.part_no, "q_no": q.q_no}
    try:
        return ex.grounding(data_dir, match, limit=2)
    except Exception:  # noqa: BLE001 - a broken pack never breaks the check
        return []


def _ideas_with_ids(data_dir: Path, topic_id: str) -> list[dict]:
    import json

    path = Path(data_dir) / "packs" / f"{topic_id}.json"
    try:
        pack = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [i for i in pack.get("key_ideas") or [] if isinstance(i, dict) and i.get("id")]


def gather(data_dir: Path, klass: int, medium: str, q: Question) -> Context:
    """The book's own text for this exercise: the packs' key ideas with their evidence quotes and
    the unit text of the sections that teach it (or the unit's passages closest to the question)."""
    from ..book.booktree import BookTree

    ctx = Context()
    grounding = _pack_ideas(data_dir, klass, q)
    for g in grounding:
        tid = str(g.get("topic_id") or "")
        if not tid:
            continue
        ctx.topics[tid] = str(g.get("title_en") or tid)
        for idea in _ideas_with_ids(data_dir, tid):
            text = str(idea.get("en") or "")
            ev = str(idea.get("evidence") or "")
            ctx.ideas[idea["id"]] = (tid, text)
            body = text + (f'\nBook: "{ev}"' if ev else "")
            ctx.sources.append(Src(idea["id"], body, idea.get("page"), tid, True))
    tree = BookTree(data_dir)
    chunks: list[dict] = []
    for book in tree.books_for(klass, medium) or tree.books_for(klass, "en"):
        chunks += [c for c in tree.book_chunks(book["book_id"])
                   if str(c.get("chapter")) == str(q.unit_no) and c.get("text")]
    if chunks:
        mine = [c for c in chunks if str(c.get("section_id")) in ctx.topics]
        if not mine:
            query = q.text + " " + " ".join(q.options)
            mine = sorted(chunks, key=lambda c: -fuzz.token_set_ratio(query, c["text"][:SOURCE_CHARS]))[:3]
        for c in mine[: MAX_SOURCES - min(len(ctx.sources), 4)]:
            ctx.sources.append(Src(str(c.get("id") or c.get("section_id")), str(c["text"])[:SOURCE_CHARS],
                                   c.get("printed_page"), str(c.get("section_id") or "") or None))
    ctx.sources = ctx.sources[:MAX_SOURCES]
    return ctx


def messages(q: Question, answer: str, ctx: Context, klass: int, talk: str, known: str = "") -> list[dict]:
    data: dict[str, str] = {}
    for s in ctx.sources:
        head = f"SOURCE {s.id}" + (f" (page {s.page})" if s.page else "")
        data[head] = f"[source id: {s.id}]\n{s.text}"
    if not ctx.sources:
        data["SOURCES"] = "(none)"
    data["EXERCISE QUESTION"] = f"{q.part_title}\n{q.text}"[:800]
    if q.options:
        data["OPTIONS"] = "\n".join(f"({LETTERS[i]}) {o}" for i, o in enumerate(q.options[:4]))
    data["STUDENT ANSWER"] = answer[:500] or "(the student asked for help and gave no answer)"
    note = ("\n- The verdict is ALREADY DECIDED (see KNOWN VERDICT). Use it as given: set verdict to it, "
            "never call any other option correct, and keep the explanation consistent with the book quote."
            if known else "")
    if known:
        data["KNOWN VERDICT"] = known
    return build_messages(TASK.format(klass=klass, talk=TALK_STYLE[talk], known=note), data,
                          "Reply now with the JSON object.")


def ask_model(msgs: list[dict], temperature: float = 0.2) -> Optional[_ModelReply]:
    """One text call through the shared client (the provider is decided per request there)."""
    try:
        res = llm.complete(msgs, json_mode=True, max_tokens=700, temperature=temperature, timeout=25.0,
                           use_cache=False)
        obj = llm.parse_json(res.text if hasattr(res, "text") else str(res))
        if not isinstance(obj, dict):
            return None
        return _ModelReply.model_validate(obj)
    except (ValidationError, ValueError, TypeError):
        return None
    except Exception:  # noqa: BLE001 - no provider, timeout: the student still gets help
        return None


# ---- output safety -------------------------------------------------------------------------------
def _safe(text: str, talk: str, limit: int = 300) -> str:
    """Model text as shown: cleaned, no contact details, and through the leak guard."""
    t = clean_text(strip_pii(text or ""), limit)
    if not t:
        return ""
    out, res = get_guard().filter(t, talk)
    return out if res.ok else ""


def _contradicts(reply: _ModelReply, options: list[str], key_idx: Optional[int]) -> bool:
    """Help text that names another option as the answer, or a different verdict than the key."""
    if key_idx is None:
        return False
    for text in (reply.why, reply.explanation, reply.kind_line):
        for m in re.finditer(r"\(\s*([a-d])\s*\)|\boption\s+([a-d])\b", str(text).lower()):
            letter = m.group(1) or m.group(2)
            if letter in LETTERS[:len(options)] and LETTERS.index(letter) != key_idx:
                return True
    return False


def _leaks_answer(hint: str, words: list[str]) -> bool:
    h = f" {_norm(hint)} "
    if re.search(r"\(\s*[a-d]\s*\)|\boption\s+[a-d]\b", hint.lower()):
        return True
    for w in words:
        nw = _norm(w)
        if len(nw) >= 3 and f" {nw} " in h:
            return True
    return False


def _supported(evidence: str, ev_id: str, ctx: Context) -> Optional[Src]:
    ev = _norm(evidence)
    if len(ev) < 6:
        return None
    ordered = sorted(ctx.sources, key=lambda s: s.id != ev_id)
    for s in ordered:
        if fuzz.partial_ratio(ev, _norm(s.text)) >= EVIDENCE_MIN:
            return s
    return None


def _figures(data_dir: Path, klass: int, medium: str, page: Optional[int]) -> list[dict]:
    if not page:
        return []
    try:
        from ..book.booktree import BookTree
        from ..book.figures import figure_url, figures_for
    except ImportError:
        return []
    root = Path(data_dir) / "figures"
    if not root.exists():
        return []
    tree = BookTree(data_dir)
    for book in tree.books_for(klass, medium) or tree.books_for(klass, "en"):
        found = figures_for(book["book_id"], int(page), root)
        if found:
            return [{"url": figure_url(book["book_id"], f["file"]), "page": f["page"]} for f in found[:2]]
    return []


# ---- progress ------------------------------------------------------------------------------------
def _session(progress: ProgressStore, profile_id: int, topic_id: str, t: float) -> int:
    row = progress.conn.execute(
        "SELECT id FROM lesson_sessions WHERE profile_id = ? AND topic_id = ? AND kind = 'exercise'"
        " AND started_at > ? ORDER BY id DESC LIMIT 1", (profile_id, topic_id, t - 1800)).fetchone()
    return int(row["id"]) if row else progress.start_session(profile_id, topic_id, "exercise", now=t)


def record(progress: ProgressStore, profile_id: int, topic_id: str, idea_id: str, status: str,
           evidence: Optional[str] = None, now: Optional[float] = None) -> float:
    """One exercise try for an idea. A miss schedules the topic's revisits (when none are
    pending), so the idea shows in Revise; "needs practice" comes from the mastery score."""
    t = time.time() if now is None else now
    sid = _session(progress, profile_id, topic_id, t)
    score = progress.record_idea(sid, idea_id, status, evidence, 0, now=t)
    if status == "missing":
        pending = progress.conn.execute(
            "SELECT 1 FROM revisits WHERE profile_id = ? AND topic_id = ? AND done_at IS NULL",
            (profile_id, topic_id)).fetchone()
        if not pending:
            progress.schedule_revisits(profile_id, topic_id, now=t)
    progress.end_session(sid, now=t)
    return score


def practised_today(conn: Any, data_dir: Path, profile_id: int, now: Optional[float] = None) -> list[dict]:
    """Ideas practised in exercises today (Indian time), newest first, each with its last status."""
    d = today(now)
    start = datetime(d.year, d.month, d.day, tzinfo=IST).timestamp()
    rows = conn.execute(
        "SELECT r.topic_id, r.idea_id, r.status, MAX(r.ts) ts FROM idea_results r JOIN lesson_sessions s"
        " ON s.id = r.session_id WHERE r.profile_id = ? AND s.kind = 'exercise' AND r.ts >= ?"
        " GROUP BY r.idea_id ORDER BY ts DESC LIMIT 12", (profile_id, start)).fetchall()
    out = []
    for r in rows:
        ideas = {i["id"]: i for i in _ideas_with_ids(data_dir, r["topic_id"])}
        text = str((ideas.get(r["idea_id"]) or {}).get("en") or r["idea_id"])
        last = conn.execute("SELECT status FROM idea_results WHERE profile_id = ? AND idea_id = ?"
                            " ORDER BY ts DESC, id DESC LIMIT 1", (profile_id, r["idea_id"])).fetchone()
        out.append({"topic_id": r["topic_id"], "idea_id": r["idea_id"], "text": text[:200],
                    "status": last["status"] if last else r["status"]})
    return out


# ---- the check -----------------------------------------------------------------------------------
def check(body: CheckBody, profile: Any, data_dir: Path, folder: Path, progress: Optional[ProgressStore],
          now: Optional[float] = None) -> dict:
    klass, medium, talk = int(profile.klass), medium_of(profile), talk_of(profile)
    q = load_question(folder, klass, medium, body.unit_no, body.part_no, body.q_no)
    answer = clean_text(body.answer or "", 500)
    picked = option_index(answer, q.options) if q.options else None
    shown = f"({LETTERS[picked]}) {q.options[picked]}" if picked is not None else answer
    help_only = not answer
    if help_only and not body.asked_help:
        body = body.model_copy(update={"asked_help": True})
    ctx = gather(data_dir, klass, medium, q)
    choice_kind = bool(q.options) and q.kind in keys_mod.KEYED_KINDS
    stored = keys_mod.lookup(folder, q.book_id, q.unit_no, q.part_no, q.q_no) if choice_kind else None
    key_idx = (LETTERS.index(stored["key"]) if stored and stored.get("status") in keys_mod.SURE
               and stored.get("key") in LETTERS[:len(q.options)] else None)
    key_page = (stored.get("page") or q.page) if key_idx is not None else None
    if choice_kind:
        # Decided by the stored answer key: the same answer always gets the same verdict, and the
        # model only words the help for a verdict it is given.
        if key_idx is not None and picked is not None:
            verdict = "right" if picked == key_idx else "wrong"
        else:
            verdict = "unsure"  # no key (not sure from the book) or no recognisable option
        known = ""
        if key_idx is not None and picked is not None:
            basis = (f"The book says: \"{stored['quote']}\" (page {key_page})." if stored.get("quote")
                     else f"No single book sentence states it; it follows from the idea on page {key_page}. "
                          "Explain it simply and do not invent a quote.")
            known = (f"The student's answer is {verdict.upper()}. The right option is "
                     f"({LETTERS[key_idx]}) {q.options[key_idx]}. {basis}")
        reply = ask_model(messages(q, shown, ctx, klass, talk, known), temperature=0.0) or _ModelReply()
        if known and _contradicts(reply, q.options, key_idx):
            reply = ask_model(messages(q, shown, ctx, klass, talk, known), temperature=0.0) or _ModelReply()
            if _contradicts(reply, q.options, key_idx):  # still off: use the book's own words instead
                reply = _ModelReply(why=str(stored.get("quote", ""))[:300], explanation=str(stored.get("quote", ""))[:400])
        src = Src("key", str(stored.get("quote", "")), key_page) if key_idx is not None else None
        right_opt = LETTERS[key_idx] if key_idx is not None else ""
    else:
        # Free text: two independent judgements at temperature 0 must agree, each with a quote
        # that really is in the book; otherwise there is no verdict.
        reply = ask_model(messages(q, shown, ctx, klass, talk), temperature=0.0) or _ModelReply()
        second = ask_model(messages(q, shown, ctx, klass, talk), temperature=0.0) or _ModelReply()
        verdict = reply.verdict if reply.verdict in ("right", "wrong") else "unsure"
        src = _supported(reply.evidence, reply.evidence_id, ctx) if verdict != "unsure" else None
        if reply.basis != "book" or src is None or second.verdict != verdict or second.basis != "book" \
                or _supported(second.evidence, second.evidence_id, ctx) is None:
            verdict = "unsure"
        right_opt = ""
    page = (src.page if src and src.page else None) or q.page
    answer_words = [w for w in reply.answer_words if isinstance(w, str)][:4]
    if right_opt:
        answer_words.append(q.options[LETTERS.index(right_opt)])

    topic_id = (src.topic_id if src and src.topic_id in ctx.topics else None) or next(iter(ctx.topics), None)
    idea_id = reply.idea_id if reply.idea_id in ctx.ideas else (src.id if src and src.idea else None)
    if idea_id is None and topic_id:
        idea_id = next((i for i, (t, _x) in ctx.ideas.items() if t == topic_id), None)
    if idea_id and idea_id in ctx.ideas:
        topic_id = ctx.ideas[idea_id][0]

    def page_hint() -> str:
        title = ctx.topics.get(topic_id or "", "") or q.part_title or "this idea"
        return line("page_hint", talk, p=page or "-", t=title[:60])

    why = _safe(reply.why, talk) if verdict != "unsure" else ""
    hint = _safe(reply.hint, talk)
    if not hint or _leaks_answer(hint, answer_words) or (src and fuzz.partial_ratio(_norm(src.text), _norm(hint)) >= 95
                                                          and len(_norm(hint)) > 20):
        hint = page_hint()
    explanation = " ".join(x for x in (_safe(reply.explanation, talk, 500), _safe(reply.example, talk)) if x)

    spoken = _safe(reply.kind_line, talk, 200)
    out: dict[str, Any] = {"verdict": verdict, "kind": "help" if help_only else "judged",
                           "celebrate_line": "", "kind_line": "", "why": "", "hint": "", "explanation": "",
                           "retry": False, "teach_back_prompt": "", "figure": [], "page": page,
                           "language": talk, "idea": None, "recorded": None}
    status: Optional[str] = None
    if help_only:
        out["verdict"] = "unsure"
        if body.try_no == 1:
            out.update(kind_line=spoken or line("help_hint", talk), hint=hint, retry=True)
        else:
            out.update(kind_line=spoken or line("help_explain", talk), explanation=explanation or page_hint(),
                       why=why)
            status = "missing"
    elif verdict == "right":
        out.update(celebrate_line=spoken or line("celebrate", talk), why=why)
        if body.asked_help or body.try_no > 1:
            out["explanation"] = explanation if body.asked_help else ""
            status = "partly"
        else:
            status = "covered"
    elif verdict == "wrong":
        if body.try_no == 1 and not body.asked_help:
            out.update(kind_line=spoken or line("try_again", talk), hint=hint, retry=True)
        else:
            out.update(kind_line=spoken or line("together", talk), why=why, explanation=explanation or page_hint())
        status = "missing"
    else:  # the book gives no basis: no verdict, just how to think about it
        out.update(kind_line=line("unsure", talk), explanation=explanation or page_hint())
        out["check_together"] = {"page": page}  # the page says "let's check this one together from page N"
    if out["explanation"]:
        out["teach_back_prompt"] = line("teach_back", talk)
        out["figure"] = _figures(data_dir, klass, medium, page)
    if out["why"] and page:
        out["why_page"] = page
    if topic_id and idea_id:
        out["idea"] = {"topic_id": topic_id, "idea_id": idea_id, "text": ctx.ideas.get(idea_id, ("", ""))[1][:200]}
        if status and progress is not None:
            try:
                score = record(progress, int(profile.id), topic_id, idea_id, status,
                               reply.evidence[:200] if src else None, now=now)
                out["recorded"] = {"status": status, "mastery": round(score, 3)}
            except Exception:  # noqa: BLE001 - progress is a nicety, never a failure
                out["recorded"] = None
    if progress is not None:
        out["practised_today"] = practised_today(progress.conn, data_dir, int(profile.id), now)
    return out


# ---- a doubt about one exercise (POST /api/explain with "exercise") ------------------------------
def explain_text(q: Question) -> str:
    """The exercise as the explanation should read it: its own text and lettered options."""
    opts = " ".join(f"({LETTERS[i]}) {o}" for i, o in enumerate(q.options[:4]))
    return f"{q.text} {opts}".strip()[:500]


def explain_sources(data_dir: Path, folder: Path, profile: Any, unit_no: int, part_no: int,
                    q_no: int) -> tuple[Question, list]:
    """The resolved exercise row and ITS book text (the packs' ideas linked to it, the unit text
    of its sections), as explanation sources. Never a free search on the question's stem: a
    generic stem such as "Choose the correct one." would land on any page."""
    from ..explain.types import Source

    klass, medium = int(profile.klass), medium_of(profile)
    q = load_question(folder, klass, medium, unit_no, part_no, q_no)
    ctx = gather(data_dir, klass, medium, q)
    out = [Source(id=s.id, text=s.text, page=s.page, topic_id=s.topic_id, klass=klass, medium=medium)
           for s in ctx.sources]
    return q, out


class ExerciseRetriever:
    """The explanation's retriever for one exercise: every search answers with that exercise's
    own sources; topics and ideas come from the normal catalog."""

    def __init__(self, base: Any, sources: list) -> None:
        self.base, self.sources = base, sources

    def search(self, query: str, *, klass: Any, medium: Any, k: int = 4):
        if klass is None:  # the "another class's book" step: there is none for this exercise
            return [], False
        return list(self.sources[:max(k, 6)]), bool(self.sources)

    def topic(self, topic_id: str):
        return self.base.topic(topic_id)

    def topic_for(self, source: Any):
        return self.base.topic(source.topic_id) if getattr(source, "topic_id", None) else None

    def idea_sources(self, topic_id: str, idea_id: Optional[str] = None):
        return self.base.idea_sources(topic_id, idea_id)
