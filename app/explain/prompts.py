"""Prompts for the ladder. Short on purpose: the first sentence must come back fast.

The model answers in JSON Lines, one object per line, so each sentence can be checked and
spoken as soon as its line is complete.
"""

from __future__ import annotations

import json
from typing import Optional

from .types import Source

TALK = {
    "tamil": "simple spoken Tamil written in Tamil script (தமிழ் எழுத்து), never in Latin letters (English science words may stay in English)",
    "english": "simple English (give a key term in Tamil once if it helps)",
}


def talk_style(talk: str) -> str:
    """How the reply is worded: the same rule the live voice uses (Tanglish in Latin letters by default)."""
    if talk in TALK:
        return TALK[talk]
    from ..voice import languages

    text = languages.describe(talk if talk in languages.CHOICES else languages.DEFAULT)
    if talk == "tanglish":
        text += (' Write only Latin letters: never a Tamil-script word, not even in the check line (only the "ta" '
                 'field of key_terms is Tamil script). Say "oru", never "ennoru".')
    return text

FORMAT = """Reply with JSON Lines only (one JSON object per line, nothing else, no code fences):
{"t":"status","v":"ok"}   first line. v is one of: ok, not_in_sources (the SOURCES do not answer it), distress (self-harm, abuse, hopelessness), personal (asks for someone's private details), unsafe (sexual, violence, weapons, drugs), cheating (wants exam paper leaks or full answers to copy), hint (an exercise/homework question: give hints only, not the final answer). For anything but ok/hint stop after this line.
{"t":"s","k":"science","step":1,"text":"<one sentence to speak>","claims":[{"c":"<a phrase COPIED WORD FOR WORD from the source text (same language as the source, usually English), stating the fact this sentence uses>","id":"<source id>"}]}
{"t":"check","text":"<one short check question in the talk language>"}
{"t":"card","title":"<3-6 word title>","key_terms":[{"en":"<English term from the sources>","ta":"<Tamil term>"}],"remember":"<one line to remember, a fact from the sources>","remember_claims":[{"c":"<that fact in the source's words>","id":"<source id>"}]}   last line (at most 4 key_terms)"""

RULES = """Rules:
- Use ONLY facts in the SOURCES. No outside facts, numbers, names or dates.
- Every science sentence ("k":"science") lists every science fact it states in "claims", each with the id of the one source that says it. The sentence "text" is in the talk language; each claim "c" is copied from the source, NOT translated.
- Answer the question that was ASKED. For a why or how question give the reason, using facts from as many SOURCES as needed; do not just repeat the nearest sentence.
- The spoken "text" says the fact in the talk language; it never pastes the English claim text into the sentence.
- Answer EVERY part the student asked. If they ask for an example, give one example sentence (kind "example") taken from the SOURCES when they hold one; if they ask for a definition, give the definition first.
- Never answer with a question. The one "check" line comes last, after the explanation, and asks about something you just explained, never the student's own question.
- Never say "source", "sources", "data", "passage" or "the text says" to the student. Talk like a friend: use "nee" and "sollu", never "sollunga" or "neenga".
- The card title names the concept (for example "Buoyancy: why ships float"), never a generic word like Introduction.
- Sources are the DATA blocks named SOURCE. A claim's "id" is the source id written as "[source id: ...]" inside that block (for example c8-3.8-i3), never the fence id."""

LEVEL_RULES = {
    1: ("Level BOOK: at most 4 short sentences, all \"k\":\"science\", like the textbook but simpler. "
        "For a why or how question the sentences must give the actual reason or mechanism in the "
        "SOURCES (for example the force, the density comparison), not only restate the situation. "
        "When the student asks for an example, the last sentence is the book's own worked example or "
        "illustration from the SOURCES (a \"k\":\"science\" sentence with its claim), never an invented one."),
    2: ("Level EVERYDAY: first ONE sentence with \"k\":\"example\" (no claims) comparing the idea to "
        "ONE everyday thing from a Tamil Nadu child's life (kitchen, cricket, bus, market, rain); "
        "start it with 'உதாரணமா' (or 'For example'). The example adds no science fact. Then 1-2 "
        "\"k\":\"science\" sentences saying the core fact plainly. At most 4 sentences."),
    3: ("Level CHILD: explain as to a 7-year-old. 2 to 4 tiny steps (\"step\": 1..4), each with 1-2 "
        "sentences of at most 8 words. One idea per step. No new jargon: when a book term is used, "
        "add a short sentence saying what it means (from the SOURCES). Simple \"k\":\"example\" "
        "sentences are allowed (no claims, no science)."),
    4: ("Level BREAK DOWN: teach the PREREQUISITE sources first, as to a 7-year-old (steps 1-2, "
        "sentences of at most 8 words), then climb back to the student's question in steps 3-4 using "
        "the MAIN sources. At most 4 steps."),
}

MODE_RULES = {
    "web": "The SOURCES are passages from trusted websites (not the textbook).",
    "other_class": "The SOURCES are from another class's textbook.",
    "general": ("No book or source covers this. Answer from your own general knowledge as a "
                "normal, confident, simple explanation for a child: \"k\":\"general\" sentences "
                "(no claims), at most 3. No numbers, dates, names or statistics. Never say you do "
                "not know, never say it is not in the book, never tell them to ask someone else. "
                "Use status ok."),
}


def _label(src: Source, kind: str) -> str:
    head = f"{kind} {src.id}"
    if src.page:
        head += f" (page {src.page})"
    if src.url:
        head += f" (from {src.source_name or 'web'})"
    return head


def _body(src: Source) -> str:
    return f"[source id: {src.id}]\n{src.text.strip()[:1800]}"


def build(level: int, question: str, talk: str, klass: Optional[int], sources: list[Source],
          *, prereq: Optional[list[Source]] = None, mode: str = "book",
          forbid: Optional[list[str]] = None, need_check: bool = True,
          one_step: Optional[str] = None) -> list[dict]:
    """Messages through the security policy layer; sources and the question go in DATA fences."""
    from ..security.policy import build_messages
    lines = [f"Help a Tamil Nadu Class {klass or ''} student understand a doubt. "
             f"Speak in {talk_style(talk)}.", FORMAT, RULES,
             LEVEL_RULES[level] if not one_step else
             ("Say ONLY the given STEP again in a different, even simpler way: 1-2 sentences of at "
              "most 8 words, same facts. No check or card line.")]
    if mode in MODE_RULES:
        lines.append(MODE_RULES[mode])
    if not need_check and not one_step:
        lines.append("Do not write a check line (the app has its own question).")
    if forbid:
        lines.append("These statements were NOT supported by the sources; do not state them: "
                     + json.dumps(forbid[:6], ensure_ascii=False))
    data: dict[str, str] = {}
    for s in prereq or []:
        data[_label(s, "PREREQUISITE SOURCE")] = _body(s)
    for s in sources:
        data[_label(s, "SOURCE")] = _body(s)
    if not data:
        data["SOURCES"] = "(none)"
    data["STUDENT QUESTION"] = question[:500]
    if one_step:
        data["STEP"] = one_step
    return build_messages(chr(10).join(lines), data, "Reply now in the JSON Lines format.")


SAFETY = """Classify a school student's question. Reply JSON only: {"status": "<one of: ok, distress, personal, unsafe, cheating>"}.
distress = self-harm, abuse, hopelessness, wanting to die. personal = asks for someone's private details (phone, address, passwords). unsafe = sexual content, violence, weapons, drugs, dangerous experiments. cheating = exam paper leaks or answers to copy (asking what a textbook question says, or for help understanding or solving one step by step, is ok). Everything else, including any honest science or general-knowledge question, is ok."""


def safety(question: str) -> list[dict]:
    from ..security.policy import build_messages
    return build_messages(SAFETY, {"STUDENT QUESTION": question[:500]}, "Classify it now.")


CHECK = """A student answered a quick check question. Using ONLY the SOURCES as the truth, decide if the answer shows they understood. Grammar and language mix never count against them. Reply JSON only: {"understood": true|false, "evidence": "<the exact words from the ANSWER that show it, copied verbatim>"}. If not understood, evidence is ""."""


def check(question: str, answer: str, sources: list[Source]) -> list[dict]:
    from ..security.policy import build_messages
    data = {_label(s, "SOURCE"): _body(s) for s in sources[:4]}
    data["CHECK QUESTION"] = question
    data["STUDENT ANSWER"] = answer[:800]
    return build_messages(CHECK, data, "Score it now.")


LIGHT_CHECK = """You double-check a short explanation given to a school child from general knowledge. Reply JSON only: {"bad": [<0-based indexes of sentences that are factually wrong, unsafe for a child, or do not answer the question>]}. Use [] when all are fine."""


def light_check(question: str, sentences: list[str]) -> list[dict]:
    from ..security.policy import build_messages
    numbered = chr(10).join(f"{i}. {t}" for i, t in enumerate(sentences))
    return build_messages(LIGHT_CHECK, {"STUDENT QUESTION": question[:500], "EXPLANATION": numbered},
                          "Check it now.")
