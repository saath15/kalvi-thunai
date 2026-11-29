"""Quiz me, with no language model: questions built only from pack content, so the right answer
is right by construction. See docs/api-practice.md.

    term_idea   which statement is about term T?    the key idea whose own terms list T
    topic_idea  which statement is from lesson L?   a key idea of L (others: other lessons, same chapter)
    term_tamil  what is English term T in Tamil?    the pack's Tamil word for T

A question id is "<type>:<topic_id>:<key>:<seed>". The server rebuilds the question from the id
and the packs to check an answer, so nothing but the choice is taken from the browser. Book
exercise MCQs are never used: the books print no answer key and the app never guesses one.
"""

from __future__ import annotations

import random
import re
import time
from dataclasses import dataclass
from typing import Any, Optional

from ..book.store import BookStore, PackNotFound

TYPES = ("term_idea", "topic_idea", "term_tamil")
SHORT = {"term_idea": "ti", "topic_idea": "to", "term_tamil": "tt"}
LONG = {v: k for k, v in SHORT.items()}
LETTERS = "abcd"
MIN_OPTIONS = 3


class BadQuestion(ValueError):
    pass


@dataclass
class Question:
    id: str
    type: str
    topic: dict
    idea_id: Optional[str]
    prompt_en: str
    prompt_ta: str
    options: list[dict]
    correct: str
    page: Optional[int]
    explanation_en: str
    explanation_ta: str

    def public(self) -> dict:
        return {"id": self.id, "type": self.type, "topic_id": self.topic["id"],
                "topic_title_en": self.topic.get("title_en"), "topic_title_ta": self.topic.get("title_ta"),
                "page": self.page, "prompt_en": self.prompt_en, "prompt_ta": self.prompt_ta,
                "options": self.options}


def _has(text: str, term: str) -> bool:
    return re.search(rf"(?<![A-Za-z]){re.escape(term.lower())}(?![A-Za-z])", text.lower()) is not None


class QuizBuilder:
    def __init__(self, store: BookStore) -> None:
        self.store = store

    # ---- content -----------------------------------------------------------------------------
    def topic(self, topic_id: str) -> dict:
        entry = self.store.by_id.get(topic_id)
        if entry is None:
            raise BadQuestion("unknown topic")
        return entry

    def _pack(self, topic_id: str) -> dict:
        try:
            return self.store.pack(topic_id)
        except (PackNotFound, OSError, ValueError):
            return {}

    def chapter_mates(self, topic: dict) -> list[dict]:
        return [t for t in self.store.topics if t["id"] != topic["id"] and t.get("class") == topic.get("class")
                and t.get("chapter") == topic.get("chapter") and t.get("term") == topic.get("term")
                and t.get("medium", "en") == topic.get("medium", "en")]

    def _ideas(self, topic: dict) -> list[dict]:
        return [i for i in topic.get("key_ideas") or [] if i.get("en") and i.get("ta")]

    # ---- building ---------------------------------------------------------------------------
    def _finish(self, qtype: str, topic: dict, key: str, seed: int, idea_id: Optional[str],
                right: dict, wrong: list[dict], prompt_en: str, prompt_ta: str, page: Optional[int],
                explanation: Optional[dict] = None) -> Optional[Question]:
        rng = random.Random(f"{qtype}:{topic['id']}:{key}:{seed}")
        seen = {right["en"].strip().lower()}
        uniq = []
        for w in wrong:
            k = w["en"].strip().lower()
            if k not in seen and w["ta"].strip() != right["ta"].strip():
                seen.add(k)
                uniq.append(w)
        rng.shuffle(uniq)
        picks = uniq[:3]
        if len(picks) + 1 < MIN_OPTIONS:
            return None
        items = picks + [right]
        rng.shuffle(items)
        options = [{"id": LETTERS[n], "text_en": it["en"], "text_ta": it["ta"]} for n, it in enumerate(items)]
        correct = LETTERS[items.index(right)]
        exp = explanation or right
        return Question(f"{SHORT[qtype]}:{topic['id']}:{key}:{seed}", qtype, topic, idea_id, prompt_en,
                        prompt_ta, options, correct, page, exp["en"], exp["ta"])

    def build(self, qtype: str, topic_id: str, key: str, seed: int) -> Optional[Question]:
        topic = self.topic(topic_id)
        ideas = {i["id"]: i for i in self._ideas(topic)}
        mates = self.chapter_mates(topic)
        if qtype in ("term_idea", "topic_idea"):
            idea = ideas.get(key)
            if idea is None:
                return None
            right = {"en": idea["en"], "ta": idea["ta"]}
            if qtype == "term_idea":
                terms = [t for t in idea.get("terms") or [] if t.strip()]
                if not terms:
                    return None
                term = random.Random(f"term:{key}:{seed}").choice(terms)
                pool = [i for t in [topic] + mates for i in self._ideas(t) if i["id"] != key
                        and not _has(i["en"], term) and not any(x.lower() == term.lower() for x in i.get("terms") or [])]
                return self._finish(qtype, topic, key, seed, key, right,
                                    [{"en": i["en"], "ta": i["ta"]} for i in pool],
                                    f'Which of these is about "{term}"?', f'"{term}" பத்தி எது சொல்லுது?',
                                    idea.get("page") or topic.get("page"))
            pool = [i for t in mates for i in self._ideas(t)]
            title_ta = topic.get("title_ta") or topic.get("title_en")
            return self._finish(qtype, topic, key, seed, key, right,
                                [{"en": i["en"], "ta": i["ta"]} for i in pool],
                                f'Which of these is from the lesson "{topic.get("title_en")}"?',
                                f'"{title_ta}" பாடத்துல வர்றது எது?', idea.get("page") or topic.get("page"))
        if qtype == "term_tamil":
            terms = [t for t in self._pack(topic_id).get("terms") or [] if t.get("en") and t.get("ta")]
            try:
                term = terms[int(key)]
            except (ValueError, IndexError):
                return None
            if any(t["en"].lower() == term["en"].lower() and t["ta"] != term["ta"] for t in terms):
                return None  # the pack gives two Tamil words for this term: not a fair question
            others = [t for m in [topic] + mates for t in self._pack(m["id"]).get("terms") or []
                      if t.get("en") and t.get("ta") and t["en"].lower() != term["en"].lower()]
            # options show the Tamil word; text_en carries the English term each one translates
            right = {"en": term["en"], "ta": term["ta"]}
            q = self._finish(qtype, topic, key, seed, None, right,
                             [{"en": t["en"], "ta": t["ta"]} for t in others],
                             f'What is "{term["en"]}" in Tamil?', f'"{term["en"]}" தமிழ்ல என்ன?',
                             topic.get("page"),
                             {"en": f'"{term["en"]}" is "{term["ta"]}" in Tamil.',
                              "ta": f'"{term["en"]}" என்பது தமிழ்ல "{term["ta"]}".'})
            if q is not None:
                for o in q.options:
                    o["text_en"] = ""  # the English term would give the answer away
            return q
        return None

    def from_id(self, qid: str) -> Question:
        parts = str(qid).split(":")
        if len(parts) != 4 or parts[0] not in LONG:
            raise BadQuestion("bad question id")
        try:
            seed = int(parts[3])
        except ValueError:
            raise BadQuestion("bad question id") from None
        q = self.build(LONG[parts[0]], parts[1], parts[2], seed)
        if q is None:
            raise BadQuestion("question cannot be rebuilt")
        return q

    # ---- choosing what to ask ---------------------------------------------------------------
    def make(self, targets: list[tuple[str, Optional[str]]], count: int, seed: int) -> list[Question]:
        out: list[Question] = []
        used: set[tuple] = set()
        rng = random.Random(seed)
        for n, (topic_id, idea_id) in enumerate(targets):
            if len(out) >= count:
                break
            try:
                topic = self.topic(topic_id)
            except BadQuestion:
                continue
            ideas = self._ideas(topic)
            if not ideas:
                continue
            idea = next((i for i in ideas if i["id"] == idea_id), None) or ideas[n % len(ideas)]
            order = list(TYPES)
            rng.shuffle(order)
            for qtype in order:
                key = idea["id"]
                if qtype == "term_tamil":
                    terms = [t for t in self._pack(topic_id).get("terms") or [] if t.get("en") and t.get("ta")]
                    if not terms:
                        continue
                    key = str(rng.randrange(len(terms)))
                if (qtype, topic_id, key) in used:
                    continue
                q = self.build(qtype, topic_id, key, rng.randrange(10_000))
                if q is not None:
                    used.add((qtype, topic_id, key))
                    out.append(q)
                    break
        return out


def targets_for(store: BookStore, progress: Any, profile: Any, limit: int = 40) -> tuple[list, str]:
    """(topic_id, idea_id) pairs to ask about, and where the first came from."""
    allowed = {t["id"] for t in store.topics if (t.get("class") or 99) <= profile.klass}
    own = [t for t in store.topics if t.get("class") == profile.klass]
    out: list[tuple[str, Optional[str]]] = []
    source = None
    weak = [(w["topic_id"], w["idea_id"]) for w in progress.weakest(profile.id, limit=limit)
            if w["topic_id"] in allowed] if progress else []
    if weak:
        out += weak
        source = "weak"
    due = [(r["topic_id"], None) for r in progress.due_revisits(profile.id)
           if r["topic_id"] in allowed] if progress else []
    if due:
        out += due
        source = source or "revisit"
    if progress is not None:
        rows = progress.conn.execute(
            "SELECT topic_id, MAX(started_at) t FROM lesson_sessions WHERE profile_id = ? GROUP BY topic_id"
            " ORDER BY t DESC LIMIT 10", (profile.id,)).fetchall()
        recent = [(r["topic_id"], None) for r in rows if r["topic_id"] in allowed]
        if recent:
            out += recent
            source = source or "recent"
    first = [(t["id"], None) for t in own[:20]]
    out += first
    source = source or "first"
    seen, uniq = set(), []
    for t in out:
        if t not in seen:
            seen.add(t)
            uniq.append(t)
    return uniq, source


def record_answer(progress: Any, profile_id: int, q: Question, correct: bool, now: Optional[float] = None) -> dict:
    """Store the result: a revision session per topic (reused for 30 minutes), the idea's status,
    revisits scheduled after a miss and a due revisit completed after a right answer."""
    t = time.time() if now is None else now
    out = {"mastery": None, "revisit_scheduled": False, "revisit_completed": False}
    topic_id = q.topic["id"]
    row = progress.conn.execute(
        "SELECT id FROM lesson_sessions WHERE profile_id = ? AND topic_id = ? AND kind = 'revision'"
        " AND started_at > ? ORDER BY id DESC LIMIT 1", (profile_id, topic_id, t - 1800)).fetchone()
    sid = row["id"] if row else progress.start_session(profile_id, topic_id, "revision", now=t)
    if q.idea_id:
        out["mastery"] = round(progress.record_idea(sid, q.idea_id, "covered" if correct else "missing",
                                                    None, 0, now=t), 3)
    pending = progress.conn.execute(
        "SELECT id, due_at FROM revisits WHERE profile_id = ? AND topic_id = ? AND done_at IS NULL ORDER BY due_at",
        (profile_id, topic_id)).fetchall()
    if not correct and not pending:
        progress.schedule_revisits(profile_id, topic_id, now=t)
        out["revisit_scheduled"] = True
    if correct:
        due = [r for r in pending if r["due_at"] <= t]
        if due:
            progress.complete_revisit(due[0]["id"], now=t)
            out["revisit_completed"] = True
    progress.end_session(sid, now=t)
    return out
