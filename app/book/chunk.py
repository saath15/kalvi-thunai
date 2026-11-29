"""Section-bounded chunking: 150-350 tokens, about 15% overlap, never crossing a section.

A "token" here is a word or punctuation mark (regex \\w+|[^\\w\\s]); for English textbook prose
that tracks the embedding tokenizers closely enough to keep chunks well under the 512-token
model limit. Blocks of different types (text, activity, do-you-know, ...) inside a section are
chunked separately so each chunk carries one type.
"""

from __future__ import annotations

import re
from typing import Iterable

TOKEN = re.compile(r"[\w\u0b80-\u0bff]+|[^\w\s\u0b80-\u0bff]")
SENT_SPLIT = re.compile(r"(?<=[.!?।])\s+(?=[A-Z0-9஀-௿(\"'])")

MIN_TOKENS = 150
MAX_TOKENS = 350
TARGET_TOKENS = 260
OVERLAP = 0.15


def n_tokens(text: str) -> int:
    return len(TOKEN.findall(text))


def sentences(text: str) -> list[str]:
    parts = [p.strip() for p in SENT_SPLIT.split(text) if p.strip()]
    out = []
    for p in parts:  # hard-split a run-on "sentence" longer than the max
        toks = p.split()
        while len(toks) > MAX_TOKENS:
            out.append(" ".join(toks[:TARGET_TOKENS]))
            toks = toks[TARGET_TOKENS:]
        if toks:
            out.append(" ".join(toks))
    return out


def _pack(units: list[tuple[str, int]]) -> list[list[tuple[str, int]]]:
    """Group (sentence, printed_page) units into windows with ~15% sentence overlap."""
    windows: list[list[tuple[str, int]]] = []
    cur: list[tuple[str, int]] = []
    cur_tok = 0
    for unit in units:
        t = n_tokens(unit[0])
        if cur and cur_tok + t > MAX_TOKENS or (cur and cur_tok >= TARGET_TOKENS):
            windows.append(cur)
            # carry the tail of the previous window as overlap
            carry: list[tuple[str, int]] = []
            ctok = 0
            for s in reversed(cur):
                st = n_tokens(s[0])
                if ctok + st > OVERLAP * cur_tok and carry:
                    break
                if st > 0.3 * MAX_TOKENS:
                    break
                carry.insert(0, s)
                ctok += st
            cur, cur_tok = list(carry), ctok
        cur.append(unit)
        cur_tok += t
    if cur:
        # merge a short tail into the previous window when it fits
        if windows and cur_tok < MIN_TOKENS:
            prev = windows[-1]
            merged = prev + [u for u in cur if u not in prev]
            if n_tokens(" ".join(u[0] for u in merged)) <= MAX_TOKENS:
                windows[-1] = merged
                return windows
        windows.append(cur)
    return windows


def chunk_section(section: dict, *, klass: int, subject: str, medium: str) -> list[dict]:
    """section: {"id", "chapter", "chapter_title", "path": [...], "blocks": [{type, text, printed_page}]}"""
    chunks: list[dict] = []
    groups: list[tuple[str, list[dict]]] = []
    for block in section["blocks"]:
        if groups and groups[-1][0] == block["type"] and block["type"] == "text":
            groups[-1][1].append(block)
        else:
            groups.append((block["type"], [block]))
    for btype, blocks in groups:
        units = [(s, b["printed_page"]) for b in blocks for s in sentences(b["text"])]
        if not units:
            continue
        for window in _pack(units):
            text = " ".join(u[0] for u in window)
            chunks.append({
                "id": f"{medium}-{section['id']}-{len(chunks) + 1:02d}",
                "class": klass,
                "subject": subject,
                "chapter": section["chapter"],
                "chapter_title": section["chapter_title"],
                "section_id": section["id"],
                "section_path": section["path"],
                "printed_page": window[0][1],
                "printed_pages": sorted({u[1] for u in window if u[1] is not None}),
                "medium": medium,
                "type": btype,
                "text": text,
                "tokens": n_tokens(text),
            })
    return chunks


def chunk_book(sections: Iterable[dict], *, klass: int, subject: str, medium: str) -> list[dict]:
    out: list[dict] = []
    for sec in sections:
        out.extend(chunk_section(sec, klass=klass, subject=subject, medium=medium))
    return out
