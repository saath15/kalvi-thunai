"""Merge every ingested book into one local search index (data/index/, git-ignored).

reindex():
  chunks.json        all chunks of all books, with a `searchable` flag
  fts.sqlite         FTS5/BM25 over searchable chunks
  vectors-<m>.npy    float32 L2-normalised vectors per embedding model (cached per book)
  lexicon.json       Tanglish/Tamil -> English terms from the books' glossaries + pack terms
  meta.json          default model (from data/packs/meta.json), books, counts, thresholds
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Optional

import numpy as np

from ..config import ROOT
from . import embed
from .index import INDEX_DIR, SEARCHABLE_TYPES, build_fts, embed_text_for
from .ingest import BOOKS, list_book_dirs, now, read_json, write_json
from .translit import is_tamil, phonetic_key, to_latin

PACKS_DIR = ROOT / "data" / "packs"
PACK_META = PACKS_DIR / "meta.json"
DEFAULT_MODEL = "e5"


def chosen_model() -> str:
    meta = read_json(PACK_META, {}) or {}
    return meta.get("embedding_model", DEFAULT_MODEL)


def _book_vectors(bdir: Path, chunks: list[dict], model: str) -> np.ndarray:
    texts = [embed_text_for(c) for c in chunks]
    digest = hashlib.sha256(json.dumps([embed.MODELS[model]["name"], texts]).encode()).hexdigest()[:16]
    path = bdir / f"vectors-{model}-{digest}.npy"
    if path.exists():
        return np.load(path)
    for old in bdir.glob(f"vectors-{model}-*.npy"):
        old.unlink()
    vecs = embed.embed_passages(model, texts) if texts else np.zeros((0, 384), np.float32)
    np.save(path, vecs)
    if os.environ.get("KT_EMBED_THREADS"):  # a bounded ingest: one model in memory at a time
        embed.unload(model)
    return vecs


def _strip_sandhi(word: str) -> str:
    """இலைக் -> இலை: drop the doubled-consonant joiner Tamil adds before the next word."""
    import re as _re

    return _re.sub(r"([கசதப]்)$", "", word) if len(word) > 3 else word


def build_lexicon(glossaries: list[dict], pack_terms: list[dict]) -> list[dict]:
    """Tanglish/Tamil -> English entries keyed by a phonetic key of the Tamil term.

    Whole terms map to their English term. A single Tamil word inside multi-word terms maps only
    to the English words those terms share (இயக்கம் in "நேர்கோட்டு இயக்கம்" = Linear motion and
    "சுழற்சி இயக்கம்" = Rotatory motion -> "motion"); otherwise it gets no entry, so "elai" is
    never mapped to "Nodes" just because இலைக் கணு contains it.
    """
    import re as _re

    out: dict[tuple, dict] = {}
    word_senses: dict[str, list[tuple[str, dict]]] = {}
    for g in glossaries + pack_terms:
        en, ta = (g.get("en") or "").strip(), (g.get("ta") or "").strip()
        if not en or not is_tamil(ta):
            continue
        for alt in [a.strip() for a in ta.replace(";", ",").split(",") if a.strip()]:
            key = phonetic_key(alt)
            if len(key) >= 3 and (key, en.lower()) not in out:
                out[(key, en.lower())] = {"key": key, "ta": alt, "latin": to_latin(alt), "en": en,
                                          "source": g.get("source", "glossary"), "book": g.get("book"),
                                          "page": g.get("printed_page"), "phrase": True}
            if " " in alt:
                for w in alt.split():
                    w = _strip_sandhi(w)
                    if len(w) >= 3 and is_tamil(w):
                        word_senses.setdefault(w, []).append((en, g))
    for w, senses in word_senses.items():
        en_sets = [set(_re.findall(r"[a-z]+", en.lower())) for en, _ in senses]
        if len({en.lower() for en, _ in senses}) < 2:
            continue
        common = set.intersection(*en_sets) - {"of", "and", "the", "a"}
        key = phonetic_key(w)
        if common and len(key) >= 3:
            en = " ".join(sorted(common))
            out.setdefault((key, en), {"key": key, "ta": w, "latin": to_latin(w), "en": en,
                                       "source": "glossary-word", "book": senses[0][1].get("book"),
                                       "page": senses[0][1].get("printed_page"), "phrase": False})
    return sorted(out.values(), key=lambda e: (e["en"].lower(), e["key"]))


def pack_terms() -> list[dict]:
    terms = []
    for p in sorted(PACKS_DIR.glob("c*.json")):
        pack = read_json(p, {}) or {}
        for t in pack.get("terms", []):
            terms.append({**t, "source": t.get("source", "pack"), "book": pack.get("book_id")})
    return terms


def reindex(models: Optional[list[str]] = None, log=print) -> dict:
    t0 = time.perf_counter()
    models = models or ["e5", "minilm"]
    all_chunks: list[dict] = []
    glossaries: list[dict] = []
    books = []
    vecs: dict[str, list[np.ndarray]] = {m: [] for m in models}
    for bdir in list_book_dirs():
        st = read_json(bdir / "status.json", {})
        if st.get("state") != "ingested":
            continue
        chunks = read_json(bdir / "chunks.json", [])
        structure = read_json(bdir / "structure.json", {})
        for g in structure.get("glossary", []):
            glossaries.append({**g, "book": st["id"]})
        for c in chunks:
            c["searchable"] = c["type"] in SEARCHABLE_TYPES and not c.get("garbled")
        searchable = [c for c in chunks if c["searchable"]]
        for m in models:
            log(f"embedding {st['id']} with {m} ({len(searchable)} chunks, cached when unchanged)")
            vecs[m].append(_book_vectors(bdir, searchable, m))
        all_chunks.extend(chunks)
        books.append({k: st.get(k) for k in ("id", "class", "medium", "term", "pages", "sections",
                                              "chunks")})
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    searchable = [c for c in all_chunks if c["searchable"]]
    write_json(INDEX_DIR / "chunks.json", all_chunks)
    build_fts(searchable, INDEX_DIR / "fts.sqlite")
    for m in models:
        mat = np.vstack(vecs[m]) if vecs[m] else np.zeros((0, 384), np.float32)
        np.save(INDEX_DIR / f"vectors-{m}.npy", mat.astype(np.float32))
    lexicon = build_lexicon(glossaries, pack_terms())
    write_json(INDEX_DIR / "lexicon.json", lexicon)
    meta = {
        "built_at": now(), "default_model": chosen_model(), "models": models, "books": books,
        "chunks": len(all_chunks), "searchable_chunks": len(searchable),
        "lexicon_entries": len(lexicon),
        "confidence": (read_json(PACK_META, {}) or {}).get("confidence",
                                                           {"min_cos_with_overlap": 0.80,
                                                            "min_cos_alone": 0.88}),
    }
    write_json(INDEX_DIR / "meta.json", meta)
    from . import index as index_mod

    index_mod.reset_index()
    log(f"index: {len(searchable)} searchable of {len(all_chunks)} chunks, {len(lexicon)} lexicon "
        f"entries, {time.perf_counter() - t0:.1f}s")
    return meta
