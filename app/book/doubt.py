"""Grounded doubt answers: hybrid top-4 chunks -> streamed LLM answer -> grounding guard.

Flow
1. Retrieve the top 4 chunks (BM25 + vectors, RRF). No key needed for this part.
2. If retrieval confidence is low and an LLM key exists, rewrite the query once with the LLM
   (cached on disk) and retrieve again.
3. Still low: answer honestly that it is not in the book, plus the nearest topic card.
4. Otherwise stream a short Tamil answer (max 3 sentences) that cites chunk ids and the printed
   page. The model may reply NOT_IN_BOOK when the chunks do not answer the question.
5. Grounding guard on the full answer: every cited chunk id must be one of the retrieved
   chunks, and the answer's key English terms must appear in those chunks. If it fails, the
   answer is withheld and replaced by the honest out-of-book reply.
Answers are cached on disk by (normalised question, retrieved chunk ids).
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from pathlib import Path
from typing import Iterator, Optional

from rapidfuzz import fuzz

from ..config import ROOT
from . import llm
from .index import TANGLISH_STOP, BookIndex, Hit

ANSWER_CACHE = ROOT / "data" / "cache" / "answers"
NOT_IN_BOOK_TA = "இது உங்க புத்தகத்துல இல்ல."
NOT_IN_BOOK_TOKEN = "NOT_IN_BOOK"
TOP_K = 4

SYSTEM = f"""You answer a Class 8 student's doubt using ONLY the textbook chunks given.
- Reply in simple spoken Tamil (Tamil script). English science words may stay in Latin script.
- At most 3 short sentences.
- After the facts you use, cite the chunk id in square brackets, like [en-c1s2-01].
- End with the printed page, like "(பக்கம் 12)".
- If the chunks do not answer the question, reply exactly {NOT_IN_BOOK_TOKEN} and nothing else.
- Never add facts that are not in the chunks."""

REWRITE_SYSTEM = """A Tamil Nadu Class 8 student asked a science doubt by voice, possibly in Tanglish (Tamil in Latin letters mixed with English) or Tamil script.
Rewrite it as a short, plain English textbook search query (5-12 words). Return JSON {"query": "..."} only."""

_CITE = re.compile(r"\[([a-z]{2}-[A-Za-z0-9_\-]+)\]")
_LATIN_WORD = re.compile(r"[A-Za-z][A-Za-z\-]{3,}")
GENERIC = TANGLISH_STOP | set("""page chunk book this that there their which these those from
into have has been were was also only when then than such some more most very like just""".split())


log = logging.getLogger("kt.doubt")


def _norm_q(q: str) -> str:
    return re.sub(r"\s+", " ", q.strip().lower())


def _cache_file(question: str, chunk_ids: list[str]) -> Path:
    h = hashlib.sha256(json.dumps([_norm_q(question), chunk_ids]).encode()).hexdigest()[:32]
    return ANSWER_CACHE / f"{h}.json"


def is_confident(index: BookIndex, query: str, hits: list[Hit]) -> bool:
    """Low confidence = no query word (or mapped term) found in the top chunks AND weak cosine."""
    if not hits:
        return False
    info = index.expand(query)
    words = set(info["content"]) | {w.lower() for e in info["mapped"] for w in e["en"].split()}
    top_text = " ".join(index.chunk(h.chunk_id)["text"].lower() for h in hits[:3])
    return confidence_signals(index, query, hits)["confident"]


def confidence_signals(index, query: str, hits: list[Hit]) -> dict:
    """Coverage = share of the query's content words (Tanglish mapped to English) found in the
    top chunks; cos = best vector similarity. Thresholds per index mode, from the calibration in
    docs/eval.md. The LLM's NOT_IN_BOOK reply and the grounding guard are the second gate."""
    info = index.expand(query)
    words = {w for w in info["content"] if len(w) > 3}
    mapped = {w.lower() for e in info["mapped"] for w in e["en"].split() if len(w) > 3}
    top_text = " ".join(index.chunk(h.chunk_id)["text"].lower() for h in hits[:3])
    found = {w for w in words | mapped if w[:5] in top_text}
    coverage = len(found) / max(1, len(words | mapped))
    cos = max((h.via.get("cos", 0.0) for h in hits[:3]), default=0.0)
    t = (index.meta.get("confidence") or {}).get(index.mode, {}) if hasattr(index, "meta") else {}
    min_cov = t.get("min_coverage", 0.34)
    min_cos = t.get("min_cos", 0.80 if index.mode == "full" else 0.76)
    ok = bool(hits) and coverage >= min_cov and cos >= min_cos
    return {"confident": ok, "coverage": round(coverage, 2), "cos": round(cos, 3)}


def rewrite_query(question: str) -> Optional[str]:
    try:
        res = llm.complete([{"role": "system", "content": REWRITE_SYSTEM},
                            {"role": "user", "content": question}],
                           json_mode=True, max_tokens=80, temperature=0.0, timeout=8)
        q = str(llm.parse_json(res.text).get("query", "")).strip()
        return q or None
    except (llm.LLMUnavailable, ValueError, AttributeError):
        return None


def grounding_check(answer: str, chunks: list[dict]) -> dict:
    """Cited ids must be retrieved ids; English key terms must occur in the chunks."""
    ids = {c["id"] for c in chunks}
    cited = _CITE.findall(answer)
    bad_cites = [c for c in cited if c not in ids]
    corpus = " ".join(c["text"].lower() for c in chunks)
    terms = [w.lower() for w in _LATIN_WORD.findall(_CITE.sub(" ", answer))
             if w.lower() not in GENERIC]
    missing = [t for t in terms if t not in corpus and fuzz.partial_ratio(t, corpus) < 90]
    supported = (len(terms) - len(missing)) / len(terms) if terms else 1.0
    ok = bool(cited) and not bad_cites and supported >= 0.75
    return {"ok": ok, "cited": cited, "bad_cites": bad_cites, "terms": terms,
            "unsupported_terms": missing, "supported_ratio": round(supported, 2)}


def answer_messages(question: str, chunks: list[dict]) -> list:
    ctx = "\n".join(f"[{c['id']}] (page {c['printed_page']}) {c['text']}" for c in chunks)
    return [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": f"CHUNKS:\n{ctx}\n\nSTUDENT'S DOUBT: {question}"}]


def not_in_book(index: BookIndex, question: str, nearest: Optional[dict]) -> dict:
    text = NOT_IN_BOOK_TA
    if nearest:
        text += f" பக்கத்துல இருக்கற தலைப்பு: {nearest.get('title_ta') or nearest['title_en']} (பக்கம் {nearest['page']})."
    return {"answer": text, "grounded": False, "in_book": False, "nearest_topic": nearest}


def answer_events(index: BookIndex, question: str, *, topic_lookup=None,
                  use_cache: bool = True, klass: Optional[int] = None,
                  medium: Optional[str] = None) -> Iterator[dict]:
    """Yield events: {"type": "retrieval"}, {"type": "delta", "text"}, {"type": "final", ...}.

    topic_lookup(chunk_id) -> topic card dict, used for the nearest-topic suggestion.
    """
    t0 = time.perf_counter()
    hits = index.hybrid(question, k=TOP_K, klass=klass, medium=medium)
    rewritten = None
    if not is_confident(index, question, hits):
        rewritten = rewrite_query(question)
        if rewritten:
            hits2 = index.hybrid(rewritten, k=TOP_K, klass=klass, medium=medium)
            if is_confident(index, rewritten, hits2):
                hits = hits2
            else:
                rewritten = None
    confident = is_confident(index, rewritten or question, hits)
    chunks = [index.chunk(h.chunk_id) for h in hits]
    nearest = topic_lookup(chunks[0]["id"]) if (topic_lookup and chunks) else None
    t_ret = (time.perf_counter() - t0) * 1000
    yield {"type": "retrieval", "chunk_ids": [c["id"] for c in chunks], "confident": confident,
           "rewritten_query": rewritten, "ms": round(t_ret, 1)}
    if not confident:
        final = not_in_book(index, question, nearest)
        final.update({"type": "final", "chunk_ids": [c["id"] for c in chunks], "reason": "low retrieval confidence"})
        yield final
        return
    cache = _cache_file(f"{index.mode}|{question}", [c["id"] for c in chunks])
    if use_cache and cache.exists():
        rec = json.loads(cache.read_text(encoding="utf-8"))
        yield {"type": "delta", "text": rec["answer"], "cached": True}
        yield {**rec, "type": "final", "cached": True,
               "first_token_ms": round((time.perf_counter() - t0) * 1000, 1)}
        return
    pieces: list[str] = []
    first_ms = None
    provider = None
    try:
        for provider, delta in llm.stream(answer_messages(question, chunks), max_tokens=350,
                                          temperature=0.2, timeout=20):
            if first_ms is None:
                first_ms = (time.perf_counter() - t0) * 1000
            pieces.append(delta)
            yield {"type": "delta", "text": delta}
    except llm.LLMUnavailable as exc:
        log.warning("doubt answer unavailable: %s", str(exc)[:200])  # detail stays on the server
        final = {"type": "final", "answer": None, "grounded": False, "in_book": True,
                 "error": "ai_unavailable", "chunk_ids": [c["id"] for c in chunks],
                 "pages": sorted({c["printed_page"] for c in chunks}), "nearest_topic": nearest}
        yield final
        return
    answer = "".join(pieces).strip()
    total_ms = (time.perf_counter() - t0) * 1000
    if NOT_IN_BOOK_TOKEN in answer:
        rec = not_in_book(index, question, nearest)
        rec.update({"reason": "model said the chunks do not answer it"})
    else:
        guard = grounding_check(answer, chunks)
        if guard["ok"]:
            rec = {"answer": answer, "grounded": True, "in_book": True, "guard": guard,
                   "nearest_topic": nearest}
        else:
            rec = not_in_book(index, question, nearest)
            rec.update({"withheld_answer": answer, "guard": guard,
                        "reason": "grounding guard failed"})
    rec.update({"chunk_ids": [c["id"] for c in chunks], "provider": provider,
                "pages": sorted({c["printed_page"] for c in chunks}),
                "first_token_ms": round(first_ms or total_ms, 1), "total_ms": round(total_ms, 1),
                "retrieval_ms": round(t_ret, 1)})
    if use_cache:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    yield {**rec, "type": "final"}


def answer(index: BookIndex, question: str, **kw) -> dict:
    final: dict = {}
    retrieval: dict = {}
    for ev in answer_events(index, question, **kw):
        if ev["type"] == "final":
            final = ev
        elif ev["type"] == "retrieval":
            retrieval = ev
    final["retrieval"] = retrieval
    return final


def in_book(index, question: str, *, classes=None, klass=None, medium=None, k: int = TOP_K) -> dict:
    """Is this question answered by the book? Stable helper for other packages.

    Returns {"in_book": bool, "coverage": float, "cos": float, "hits": [search dicts]}.
    Retrieval alone is a weak out-of-syllabus gate (see docs/eval.md); the LLM's NOT_IN_BOOK
    reply and the grounding guard are the second gate.
    """
    hits = index.hybrid(question, k=TOP_K, klass=klass, medium=medium, classes=classes)
    sig = confidence_signals(index, question, hits)
    return {"in_book": sig["confident"], "coverage": sig["coverage"], "cos": sig["cos"],
            "index": index.mode,
            "hits": index.search(question, k=max(k, TOP_K), klass=klass, medium=medium, classes=classes)}
