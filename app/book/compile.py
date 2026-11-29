"""Compile topic packs (one per book section), validate them, write data/packs + data/topics.json.

Contract v4 (app/book/packs.py): the LLM writes key ideas and names their chunk; code picks the
evidence sentence, so every stored quote is a verbatim single book sentence. Sections are batched
one LLM call per unit (split when long). Committed output is compact by design (packs only,
never book text): key ideas in our own words, one book sentence as evidence per idea, printed
pages, chunk ids, terms, probes, exercise-question references (the book's own questions labelled
to this section), prerequisite links with evidence, story bank (approved:false), provenance.

Spend: every LLM call goes through the usage meter (logs/usage.jsonl); pack-compile Sarvam spend
is also tracked per book in data/cache/compile_spend.json and copied into MANIFEST.json. A section
is never recompiled while its source hash (chunk texts + prompt version) is unchanged.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Optional

from ..config import ROOT
from . import llm
from .index import BookIndex, get_retriever, reset_index
from .ingest import list_book_dirs, now, read_json, write_json
from .packs import (IDEAS_RULES, IDEAS_SCHEMA, story_messages, tamil_words, validate_ideas,
                    validate_story)
from .translit import is_tamil

DATA = ROOT / "data"
PACKS = DATA / "packs"
EVAL = DATA / "eval"
PROMPT_VERSION = 4
MIN_TEACHABLE = 4
PHOTOSYNTHESIS = re.compile(r"photosynth", re.I)
SPEND_FILE = DATA / "cache" / "compile_spend.json"
SARVAM_COMPILE_STOP_INR = 32.0  # soft stop; the hard cap agreed for pack compiles is 35 INR
NOTE = ("Key ideas, Tamil text, probes and stories were drafted by a language model from the cited chunks; a "
        "Tamil-speaking teacher must proofread them before use.")


# ---- inputs --------------------------------------------------------------------------------

def _secno(no: str) -> tuple:
    parts = no.split(".")
    tail = parts[1] if len(parts) > 1 else "0"
    return (int(parts[0]), int(re.sub(r"\D", "", tail) or 0))


def _sections() -> tuple[list[dict], dict, dict]:
    secs, by_id, chunks_by_sec = [], {}, {}
    for bdir in list_book_dirs():
        st = read_json(bdir / "status.json", {})
        if st.get("state") != "ingested" or st.get("medium") != "en":
            continue
        structure = read_json(bdir / "structure.json", {})
        for c in read_json(bdir / "chunks.json", []):
            if c.get("type") != "exercise-question" and not c.get("garbled"):
                chunks_by_sec.setdefault(c["section_id"], []).append(c)
        for u in structure["units"]:
            for s in u["sections"]:
                if s.get("kind") == "summary":
                    continue
                rec = {**{k: v for k, v in s.items() if k != "blocks"}, "book_id": st["id"],
                       "class": st["class"], "term": st.get("term"), "medium": "en"}
                secs.append(rec)
                by_id[s["id"]] = rec
    secs.sort(key=lambda s: (s["class"], s["term"] or 0, s["chapter"], _secno(s["no"])))
    return secs, by_id, chunks_by_sec


_tm_raw: dict[str, str] = {}


def tamil_medium_titles() -> dict[str, str]:
    """Section id -> the Tamil-medium book's own title (PDF text; may have font errors), used only
    as a hint in the prompt."""
    if _tm_raw:
        return _tm_raw
    for bdir in list_book_dirs():
        st = read_json(bdir / "status.json", {}) or {}
        if st.get("medium") != "ta" or st.get("state") != "ingested":
            continue
        for u in (read_json(bdir / "structure.json", {}) or {}).get("units", []):
            for s in u["sections"]:
                t = re.sub(r"\s*\([^)]*\)?\s*$", "", s["title"]).strip()
                if is_tamil(t) and not s["no"].endswith((".0", ".pr")):
                    _tm_raw[s["id"]] = t
    return _tm_raw


def tamil_terms() -> list[dict]:
    """Clean en/ta pairs from every ingested book's glossary (EM end glossary, TM glossary)."""
    out = []
    for bdir in list_book_dirs():
        st = read_json(bdir / "structure.json", {}) or {}
        for g in st.get("glossary", []):
            if is_tamil(g.get("ta", "")) and not re.search(r"[A-Za-z�]", g["ta"]):
                out.append({**g, "book": st.get("book_id")})
    return out


def gold_questions() -> dict[str, list[dict]]:
    by_sec: dict[str, list[dict]] = {}
    for f in sorted(EVAL.glob("gold_*.json")):
        for qid, g in (read_json(f, {}) or {}).items():
            if g.get("section"):
                by_sec.setdefault(g["section"], []).append({"id": qid, **g})
    return by_sec


def _glossary_for(section_text: str, glossary: list[dict]) -> list[dict]:
    low = section_text.lower()
    return [g for g in glossary if g["en"].lower() in low][:60]


def _candidates(index: BookIndex, sec: dict, chunks: list[dict], order: dict, all_secs: dict) -> list[dict]:
    """Earlier sections this one may build on: same unit earlier + retrieved earlier or lower-class."""
    me = order[sec["id"]]
    out: dict[str, dict] = {}
    for sid, s in all_secs.items():
        if s["chapter"] == sec["chapter"] and s["book_id"] == sec["book_id"] and order[sid] < me:
            out[sid] = s
    query = sec["title"] + ". " + " ".join(c["text"] for c in chunks[:2])[:600]
    for h in index.hybrid(query, k=25, pool=60, medium="en"):
        sid = index.chunk(h.chunk_id)["section_id"]
        if sid in all_secs and order.get(sid, 1e9) < me and sid not in out:
            out[sid] = all_secs[sid]
        if len(out) >= 18:
            break
    return [{"id": sid, "title": f"Class {s['class']} {s['path'][0]} > {s['title']}"} for sid, s in out.items()]


# ---- spend and caching ---------------------------------------------------------------------

def source_hash(chunks: list[dict]) -> str:
    blob = json.dumps([PROMPT_VERSION, [(c["id"], c["text"]) for c in chunks]], ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:20]


def _up_to_date(sec: dict, chunks: list[dict]) -> bool:
    old = read_json(PACKS / f"{sec['id']}.json")
    return bool(old) and old.get("provenance", {}).get("source_hash") == source_hash(chunks)


def compile_spend() -> float:
    return float((read_json(SPEND_FILE, {}) or {}).get("sarvam_inr", 0.0))


_spend_lock = threading.Lock()


def _add_spend(res, book: str, kind: str = "ideas") -> None:
    if res.provider == "sarvam" and not res.cached:
        with _spend_lock:
            d = read_json(SPEND_FILE, {}) or {}
            d["sarvam_inr"] = round(float(d.get("sarvam_inr", 0.0)) + res.cost_inr, 4)
            per = d.setdefault("per_book", {})
            per[book] = round(float(per.get(book, 0.0)) + res.cost_inr, 4)
            d.setdefault("calls", []).append({"ts": now(), "book": book, "kind": kind, "model": res.model,
                                              "in": res.tokens_in, "out": res.tokens_out,
                                              "inr": round(res.cost_inr, 4)})
            write_json(SPEND_FILE, d)


def _pick_model(model: str) -> str:
    if model.startswith("sarvam") and compile_spend() >= SARVAM_COMPILE_STOP_INR:
        return "gemini"
    return model


def _complete_json(msgs, *, model, max_tokens, temperature, book, kind="ideas"):
    """One LLM call returning parsed JSON; a parse failure retries once without the cache."""
    last = None
    for attempt in range(2):
        res = llm.complete(msgs, json_mode=True, max_tokens=max_tokens, temperature=temperature,
                           model=_pick_model(model), timeout=300, use_cache=(attempt == 0))
        _add_spend(res, book, kind)
        try:
            return res, llm.parse_json(res.text)
        except ValueError as exc:
            last = exc
    raise ValueError(f"model output was not valid JSON twice: {last}")


# ---- ideas -----------------------------------------------------------------------------------

def _unit_system() -> str:
    return (IDEAS_RULES + "Treat each SECTION separately: its key ideas come only from its own "
            "chunks, and its prerequisites only from the EARLIER SECTIONS listed under it.\n" + IDEAS_SCHEMA)


def _group_prompt(group: list[dict], chunks_by_sec: dict, glossary: list[dict], cands: dict) -> str:
    lines = []
    for sec in group:
        lines.append(f"=== SECTION {sec['id']}: {' > '.join(sec['path'])} (printed page {sec['printed_page']})")
        hint = tamil_medium_titles().get(sec["id"])
        if hint:
            lines.append(f"TAMIL-MEDIUM BOOK TITLE (from PDF text, may have spelling errors; correct them for title_ta): {hint}")
        lines.append("CHUNKS:")
        for c in chunks_by_sec[sec["id"]]:
            lines.append(f"[{c['id']}] (page {c['printed_page']}, {c['type']}) {c['text']}")
        lines.append("EARLIER SECTIONS (possible prerequisites):")
        lines += [f"- {e['id']}: {e['title']}" for e in cands[sec["id"]]]
        lines.append("")
    text = " ".join(c["text"] for s in group for c in chunks_by_sec[s["id"]])
    gl = _glossary_for(text, glossary)
    if gl:
        lines.append("GLOSSARY TERMS FROM THE BOOKS (en = ta):")
        lines += [f"- {g['en']} = {g['ta']}" for g in gl]
    return "\n".join(lines)


def _groups(secs: list[dict], chunks_by_sec: dict, budget_tokens: int = 6500) -> list[list[dict]]:
    out, cur, size = [], [], 0
    for s in secs:
        t = sum(c.get("tokens", 300) for c in chunks_by_sec[s["id"]])
        if cur and (size + t > budget_tokens or len(cur) >= 6):
            out.append(cur)
            cur, size = [], 0
        cur.append(s)
        size += t
    if cur:
        out.append(cur)
    return out


def _prereq_titles(pack: dict, by_id: dict) -> None:
    for p in pack["prerequisites"]:
        s = by_id.get(p["section_id"])
        if s:
            p.update({"title_en": s["title"], "class": s["class"], "term": s["term"], "chapter": s["chapter"]})


def build_pack(sec, chunks, raw, cands, questions, model_info: dict, by_id) -> dict:
    chunks_by_id = {c["id"]: c for c in chunks}
    if not raw:
        clean = {"title_ta": "", "key_ideas": [], "terms": [], "prerequisites": []}
        dropped = [{"what": "section", "reason": "model returned nothing for this section"}]
    else:
        clean, dropped = validate_ideas(raw, chunks_by_id, sec["id"], {c["id"] for c in cands})
    ideas = clean["key_ideas"]
    for n, idea in enumerate(ideas, 1):
        idea["id"] = f"{sec['id']}-i{n}"
    pages = sorted({c["printed_page"] for c in chunks if c["printed_page"]})
    old = read_json(PACKS / f"{sec['id']}.json", {}) or {}
    pack = {
        "id": sec["id"], "section_id": sec["id"], "book_id": sec["book_id"], "class": sec["class"],
        "term": sec["term"], "medium": "en", "subject": "science", "chapter": sec["chapter"],
        "chapter_title": sec["chapter_title"], "section_no": sec["no"], "title_en": sec["title"],
        "title_ta": clean["title_ta"],
        "page": sec["printed_page"] or (pages[0] if pages else None), "pages": pages,
        "key_ideas": [{k: i[k] for k in ("id", "en", "ta", "probe_ta", "terms", "evidence",
                                         "chunk_id", "page", "evidence_score")} for i in ideas],
        "terms": clean["terms"],
        "probes": [{"idea_id": i["id"], "ta": i["probe_ta"]} for i in ideas],
        "prerequisites": clean["prerequisites"],
        "exercise_questions": [{"id": q["id"], "text": q["question"], "part": q["part"],
                                "printed_page": q["printed_page"]} for q in questions],
        # stories are kept across recompiles only while they still reference existing ideas
        "story_bank": [s for s in old.get("story_bank", [])
                       if set(s.get("covers", [])) <= {i["id"] for i in ideas}],
        "provenance": {
            "title_ta_source": "llm, from the Tamil-medium book title" if sec["id"] in tamil_medium_titles() else "llm",
            "source_chunks": [c["id"] for c in chunks], **model_info,
            "compiled_at": now(), "prompt_version": PROMPT_VERSION, "batched": True,
            "evidence": "picked by code: best-matching single sentence of the cited chunk",
            "source_hash": source_hash(chunks), "dropped": dropped, "needs_proofreading": True,
            "note": NOTE,
        },
    }
    _prereq_titles(pack, by_id)
    return pack


def _compile_group(group, chunks_by_sec, glossary, cands, gold, by_id, model):
    book = group[0]["book_id"]
    msgs = [{"role": "system", "content": _unit_system()},
            {"role": "user", "content": _group_prompt(group, chunks_by_sec, glossary, cands)}]
    res, raw = _complete_json(msgs, model=model, max_tokens=8000, temperature=0.2, book=book)
    got = {str(s.get("section_id")): s for s in (raw.get("sections") or []) if isinstance(s, dict)}
    info = {"model": res.model, "provider": res.provider}
    packs = [build_pack(sec, chunks_by_sec[sec["id"]], got.get(sec["id"], {}), cands[sec["id"]],
                        gold.get(sec["id"], []), info, by_id) for sec in group]
    for p in packs:
        write_json(PACKS / f"{p['id']}.json", p)
    return packs


def compile_all(book: Optional[str] = None, limit: Optional[int] = None, stories: bool = False,
                workers: int = 4, model: str = "gemini", sections: Optional[list[str]] = None,
                skip_done: bool = True, log=print) -> dict:
    """Compile packs one LLM call per group of sections (a unit, split when long)."""
    reset_index()
    index = get_retriever(DATA)
    if not isinstance(index, BookIndex):
        raise RuntimeError("build the full index first (python -m app.book reindex)")
    secs, by_id, chunks_by_sec = _sections()
    order = {s["id"]: i for i, s in enumerate(secs)}
    glossary = tamil_terms()
    gold = gold_questions()
    todo = [s for s in secs if (book is None or s["book_id"] == book) and chunks_by_sec.get(s["id"])]
    if sections:
        todo = [s for s in todo if s["id"] in set(sections)]
    elif skip_done:
        todo = [s for s in todo if not _up_to_date(s, chunks_by_sec[s["id"]])]
    PACKS.mkdir(parents=True, exist_ok=True)
    cands = {s["id"]: _candidates(index, s, chunks_by_sec[s["id"]], order, by_id) for s in todo}
    units: dict[tuple, list[dict]] = {}
    for s in todo:
        units.setdefault((s["book_id"], s["chapter"]), []).append(s)
    groups = [g for u in units.values() for g in _groups(u, chunks_by_sec)]
    if limit:
        groups = groups[:limit]
    log(f"{len(todo)} sections in {len(groups)} LLM groups (model {model}; Sarvam compile spend so far "
        f"{compile_spend():.2f} INR, soft stop at {SARVAM_COMPILE_STOP_INR})")
    done, failed = [], []
    lock = threading.Lock()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(_compile_group, g, chunks_by_sec, glossary, cands, gold, by_id, model): g
                for g in groups}
        for f in as_completed(futs):
            g = futs[f]
            try:
                for p in f.result():
                    with lock:
                        done.append(p["id"])
                        log(f"pack {p['id']}: {len(p['key_ideas'])} ideas, {len(p['prerequisites'])} prereqs, "
                            f"dropped {len(p['provenance']['dropped'])} [{p['provenance']['model']}]")
            except Exception as exc:  # keep going; report at the end
                with lock:
                    failed.append({"sections": [s["id"] for s in g], "error": str(exc)[:300]})
                    log(f"group {[s['id'] for s in g]} FAILED: {str(exc)[:200]}")
    summary = write_topics(log=log)
    record_manifest_compile()
    summary.update({"compiled": len(done), "failed": failed,
                    "sarvam_compile_spend_inr": round(compile_spend(), 3)})
    return summary


def revalidate_from_cache(book: Optional[str] = None, log=print) -> dict:
    """Rebuild packs from LLM outputs already in data/cache/llm (no spend): the newest cached
    batched output per section is validated again under the current contract."""
    secs, by_id, chunks_by_sec = _sections()
    order = {s["id"]: i for i, s in enumerate(secs)}
    index = get_retriever(DATA)
    gold = gold_questions()
    latest: dict[str, tuple[float, dict, dict]] = {}
    for f in (llm.CACHE_DIR).glob("*.json"):
        rec = read_json(f, {}) or {}
        try:
            raw = llm.parse_json(rec.get("text", ""))
        except ValueError:
            continue
        if not isinstance(raw, dict) or not isinstance(raw.get("sections"), list):
            continue
        for s in raw["sections"]:
            sid = str(s.get("section_id", "")) if isinstance(s, dict) else ""
            if sid in by_id and s.get("key_ideas") is not None and (book is None or by_id[sid]["book_id"] == book):
                if sid not in latest or rec.get("ts", 0) > latest[sid][0]:
                    latest[sid] = (rec.get("ts", 0), s, {"model": rec.get("model"), "provider": rec.get("provider")})
    n = 0
    for sid, (_, raw, info) in latest.items():
        sec = by_id[sid]
        cands = _candidates(index, sec, chunks_by_sec[sid], order, by_id)
        pack = build_pack(sec, chunks_by_sec[sid], raw, cands, gold.get(sid, []), info, by_id)
        pack["provenance"]["revalidated_from_cache"] = True
        write_json(PACKS / f"{sid}.json", pack)
        n += 1
    summary = write_topics(log=log)
    record_manifest_compile()
    summary["revalidated"] = n
    return summary


# ---- demo stories -----------------------------------------------------------------------------

def demo_topics(classes=(8, 9), n: int = 10) -> list[str]:
    """Sections with the most complete idea sets (most validated ideas, best evidence scores)."""
    packs = [read_json(p) for p in PACKS.glob("c*.json")]
    packs = [p for p in packs if p and p["class"] in classes and len(p["key_ideas"]) >= MIN_TEACHABLE]
    packs.sort(key=lambda p: (-len(p["key_ideas"]),
                              -sum(i["evidence_score"] for i in p["key_ideas"]) / len(p["key_ideas"])))
    return [p["id"] for p in packs[:n]]


def compile_stories(section_ids: list[str], model: str = "sarvam:sarvam-105b-conversations",
                    cap_inr: float = 3.0, log=print) -> dict:
    """One story per topic: one call, plus one retry quoting the failed word count."""
    spent = 0.0
    out = {}
    for sid in section_ids:
        p = read_json(PACKS / f"{sid}.json")
        ideas = p["key_ideas"]
        ids = [i["id"] for i in ideas]
        story, drops, words = None, [], None
        for attempt in range(2):
            if spent >= cap_inr:
                drops.append({"what": "story", "reason": f"story budget {cap_inr} INR reached"})
                break
            res, raw = _complete_json(story_messages(p["title_en"], ideas, retry_words=words),
                                      model=model, max_tokens=1500, temperature=0.7,
                                      book=p["book_id"], kind="story")
            spent += res.cost_inr if not res.cached else 0.0
            story, drop = validate_story(raw if isinstance(raw, dict) else {}, ids)
            if story:
                story.update({"id": f"{sid}-s1", "model": res.model, "provider": res.provider,
                              "attempts": attempt + 1})
                break
            drops.append(drop)
            words = drop.get("words")
        p["story_bank"] = [story] if story else []
        p["provenance"]["story_attempts"] = drops
        write_json(PACKS / f"{sid}.json", p)
        out[sid] = {"ok": bool(story), "words": story["word_count"] if story else words,
                    "reasons": [d["reason"] for d in drops]}
        log(f"story {sid}: {'ok' if story else 'none'} {out[sid]}")
    record_manifest_compile()
    return {"stories": out, "spent_inr": round(spent, 4)}


# ---- outputs ---------------------------------------------------------------------------------

def record_manifest_compile() -> None:
    """Per book in MANIFEST.json: packs written, compiling models, Sarvam compile spend."""
    from .ingest import MANIFEST

    man = read_json(MANIFEST, {}) or {}
    spend = (read_json(SPEND_FILE, {}) or {}).get("per_book", {})
    stats: dict[str, dict] = {}
    for f in PACKS.glob("c*.json"):
        p = read_json(f, {}) or {}
        s = stats.setdefault(p.get("book_id", "?"), {"packs": 0, "models": {}, "key_ideas": 0, "stories": 0})
        s["packs"] += 1
        s["key_ideas"] += len(p.get("key_ideas", []))
        s["stories"] += len(p.get("story_bank", []))
        m = p.get("provenance", {}).get("model", "?")
        s["models"][m] = s["models"].get(m, 0) + 1
    for b in man.get("books", []):
        if b["id"] in stats:
            b["pack_compile"] = {**stats[b["id"]], "sarvam_inr": round(spend.get(b["id"], 0.0), 3),
                                 "updated_at": now()}
    write_json(MANIFEST, man)


def write_topics(log=print) -> dict:
    """data/topics.json = teachable packs (>= 4 validated ideas); thinner packs listed separately."""
    packs = [read_json(p) for p in sorted(PACKS.glob("c*.json"))]
    packs = [p for p in packs if p]
    packs.sort(key=lambda p: (p["class"], p["term"] or 0, p["chapter"], _secno(p["section_no"])))
    teach, thin = [], []
    for p in packs:
        entry = {
            "id": p["id"], "title_en": p["title_en"], "title_ta": p["title_ta"], "class": p["class"],
            "term": p["term"], "medium": p["medium"], "chapter": p["chapter"],
            "chapter_title": p["chapter_title"], "page": p["page"], "pages": p["pages"],
            "section_id": p["section_id"], "pack": f"packs/{p['id']}.json",
            "prerequisites": [q["section_id"] for q in p["prerequisites"]],
            "key_ideas": [{k: i[k] for k in ("id", "en", "ta", "probe_ta", "terms", "chunk_id", "page")}
                          for i in p["key_ideas"][:6]],
        }
        ok = len(entry["key_ideas"]) >= MIN_TEACHABLE and is_tamil(p["title_ta"] or "") and p["page"]
        if ok:
            teach.append(entry)
        else:
            thin.append({k: entry[k] for k in ("id", "title_en", "class", "term", "chapter", "page", "pack")}
                        | {"ideas": len(p["key_ideas"])})
    photo = [t for t in teach if PHOTOSYNTHESIS.search(t["title_en"])]
    if photo:  # the demo opens on photosynthesis when the books have such a section
        teach = photo[:1] + [t for t in teach if t is not photo[0]]
    doc = {
        "note": "Index of topic packs built from Tamil Nadu State Board science textbooks. "
                "Only sections with at least 4 validated key ideas are teachable topics; thinner "
                "sections keep their pack (listed under other_packs) but are not padded.",
        "built_at": now(), "count": len(teach), "topics": teach, "other_packs": thin,
    }
    write_json(DATA / "topics.json", doc)
    log(f"topics.json: {len(teach)} teachable topics, {len(thin)} thinner packs")
    return {"topics": len(teach), "thin_packs": len(thin), "packs": len(packs)}
