"""Retrieval eval on real data: recall@3, recall@5 and MRR, per retriever, model, index mode,
class and medium.

Queries (all real):
  data/eval/gold_<book>.json   the book's own exercise questions, each labelled once with the
                               section that answers it (LLM-labelled, spot-checked by hand)
  data/eval/tanglish.json      hand-written Tanglish paraphrases of real questions / topics
The ranking unit is the section: chunk hits collapse to their section's best rank.
Modes: "full" (data/index, if built) and "packs-only" (in-memory index over data/packs).
Writes data/eval/last_eval.json.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Optional

from ..config import ROOT
from .index import BookIndex, PackIndex, fuse
from .ingest import now, read_json, write_json

EVAL = ROOT / "data" / "eval"
_CONTENT = re.compile(r"[A-Za-z]{3,}|[஀-௿]+")


def load_queries() -> list[dict]:
    qs = []
    for f in sorted(EVAL.glob("gold_*.json")):
        book = f.stem[len("gold_"):]
        meta = book.split("-")
        klass = int(meta[0][1:])
        medium = meta[2]
        for qid, g in (read_json(f, {}) or {}).items():
            if not g.get("section"):
                continue
            text = g["question"]
            if g.get("options"):
                text += " " + " ".join(re.sub(r"^[a-dA-D]\)\s*", "", o) for o in g["options"])
            text = re.sub(r"_{2,}", " ", text)
            if len(_CONTENT.findall(text)) < 3:
                continue
            qs.append({"id": qid, "query": text, "gold": [g["section"]], "kind": "exercise",
                       "class": klass, "medium": medium, "book": book})
    for t in (read_json(EVAL / "tanglish.json", {}) or {}).get("queries", []):
        qs.append({**t, "kind": "tanglish", "gold": t["gold"] if isinstance(t["gold"], list) else [t["gold"]]})
    return qs


def _ranked_sections(index, hits) -> list[str]:
    seen: list[str] = []
    for h in hits:
        s = index.chunk(h.chunk_id)["section_id"]
        if s not in seen:
            seen.append(s)
    return seen


def _rank(index, hits, gold) -> Optional[int]:
    for i, s in enumerate(_ranked_sections(index, hits)):
        if s in gold:
            return i + 1
    return None


def _score(ranks: list) -> dict:
    n = len(ranks) or 1
    return {"n": len(ranks),
            "recall@3": round(sum(1 for r in ranks if r and r <= 3) / n, 3),
            "recall@5": round(sum(1 for r in ranks if r and r <= 5) / n, 3),
            "mrr": round(sum(1.0 / r for r in ranks if r) / n, 3)}


def run_one(index, queries: list[dict], filtered: bool = True) -> dict:
    """Score bm25 / vector / fused for one retriever over the queries it can answer."""
    groups: dict[str, dict[str, list]] = {}
    misses = []
    t_vec, t_fused = [], []
    for q in queries:
        kw = {"klass": q["class"], "medium": "en"} if filtered else {}
        b = index.bm25(q["query"], 30, **kw)
        t0 = time.perf_counter()
        v = index.vector(q["query"], 30, **kw)
        t_vec.append((time.perf_counter() - t0) * 1000)
        t1 = time.perf_counter()
        f = fuse([b, v], 15)
        t_fused.append((time.perf_counter() - t1) * 1000 + t_vec[-1])
        keys = ["all", f"class {q['class']}", f"class {q['class']} {q['kind']}", q["kind"]]
        for name, hits in (("bm25", b), ("vector", v), ("fused", f)):
            r = _rank(index, hits, q["gold"])
            for k in keys:
                groups.setdefault(k, {}).setdefault(name, []).append(r)
            if name == "fused" and (r is None or r > 5):
                misses.append({"id": q["id"], "kind": q["kind"], "rank": r, "gold": q["gold"],
                               "got": _ranked_sections(index, f)[:3], "query": q["query"][:120]})
    med = lambda xs: round(sorted(xs)[len(xs) // 2], 2) if xs else None  # noqa: E731
    return {"groups": {k: {n: _score(v) for n, v in d.items()} for k, d in groups.items()},
            "misses": misses, "vector_ms_median": med(t_vec), "hybrid_ms_median": med(t_fused)}


def run(models: list[str] = ("e5", "minilm"), log=print) -> dict:
    queries = load_queries()
    out: dict = {"ran_at": now(), "queries": len(queries),
                 "by_kind": {k: sum(1 for q in queries if q["kind"] == k) for k in ("exercise", "tanglish")},
                 "modes": {}}
    if (ROOT / "data" / "index" / "meta.json").exists():
        for m in models:
            idx = BookIndex(model=m)
            if idx.vectors is None:
                continue
            classes = {d["class"] for d in idx.docs.values()}
            qs = [q for q in queries if q["class"] in classes]
            out["modes"][f"full/{m}"] = run_one(idx, qs)
            log(f"full/{m}: {len(qs)} queries done")
    packs = PackIndex()
    if packs.docs:
        covered = {d["section_id"] for d in packs.docs.values()}
        classes = {d["class"] for d in packs.docs.values()}
        qs = [q for q in queries if q["class"] in classes]
        res = run_one(packs, qs)
        res["note"] = (f"{len(covered)} sections have packs; queries whose gold section has no pack "
                       "count as misses")
        out["modes"][f"packs-only/{packs.model}"] = res
        log(f"packs-only: {len(qs)} queries done")
    summary = {}
    for mode, r in out["modes"].items():
        a = r["groups"].get("all", {}).get("fused")
        if a:
            summary[mode] = a
    out["summary"] = summary
    per_book = {}
    full = next((r for k, r in out["modes"].items() if k.startswith("full/e5")), None)
    if full:
        for k, g in full["groups"].items():
            m = re.fullmatch(r"class (\d+)", k)
            if m:
                per_book[f"class {m.group(1)}"] = g["fused"]
    out["per_class"] = per_book
    write_json(EVAL / "last_eval.json", out)
    return out


def table(out: dict) -> str:
    lines = ["| mode / model | group | retriever | n | recall@3 | recall@5 | MRR |",
             "|---|---|---|---|---|---|---|"]
    for mode, r in out["modes"].items():
        for g in sorted(r["groups"], key=lambda k: (k != "all", k)):
            for name in ("bm25", "vector", "fused"):
                s = r["groups"][g][name]
                lines.append(f"| {mode} | {g} | {name} | {s['n']} | {s['recall@3']} | {s['recall@5']} | {s['mrr']} |")
    return "\n".join(lines)


def main(models=("e5", "minilm"), json_out: Optional[str] = None) -> int:
    out = run(list(models))
    print(table(out))
    for mode, r in out["modes"].items():
        print(f"\n{mode}: {len(r['misses'])} fused misses @5; vector median {r['vector_ms_median']} ms, "
              f"hybrid median {r['hybrid_ms_median']} ms")
        for m in r["misses"][:40]:
            print(f"  {m['id']} rank={m['rank']} gold={m['gold']} got={m['got']} :: {m['query'][:90]}")
    if json_out:
        Path(json_out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0
