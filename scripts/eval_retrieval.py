"""Retrieval eval on real data: recall@3, recall@5 and MRR per retriever and embedding model.

Queries live in data/eval/queries.json:
  {"id", "query", "kind": "exercise" | "tanglish", "gold": [section ids], "source": "..."}
A hit is correct when the retrieved chunk's section (or its parent section) is in gold.
Ranking unit is the section: duplicate sections in the chunk list collapse to their best rank.

Usage: python scripts/eval_retrieval.py [--models e5,minilm] [--log "note"] [--json out.json]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.book.index import BookIndex, fuse  # noqa: E402

QUERIES = ROOT / "data" / "eval" / "queries.json"


def section_match(chunk_section: str, gold: list[str]) -> bool:
    return any(chunk_section == g or chunk_section.startswith(g + ".") or g.startswith(chunk_section + ".")
               for g in gold)


def ranked_sections(index: BookIndex, hits) -> list[str]:
    seen: list[str] = []
    for h in hits:
        s = index.chunk(h.chunk_id)["section_id"]
        if s not in seen:
            seen.append(s)
    return seen


def score(ranks: list[int | None]) -> dict:
    n = len(ranks)
    r3 = sum(1 for r in ranks if r and r <= 3) / n
    r5 = sum(1 for r in ranks if r and r <= 5) / n
    mrr = sum(1.0 / r for r in ranks if r) / n
    return {"n": n, "recall@3": round(r3, 3), "recall@5": round(r5, 3), "mrr": round(mrr, 3)}


def first_rank(index: BookIndex, hits, gold: list[str]) -> int | None:
    for i, s in enumerate(ranked_sections(index, hits)):
        if section_match(s, gold):
            return i + 1
    return None


def run(models: list[str], queries: list[dict]) -> dict:
    results: dict = {}
    misses: dict = {}
    for model in models:
        index = BookIndex(model=model)
        if index.vectors is None:
            print(f"skip {model}: no vectors file")
            continue
        per = {"bm25": [], "vector": [], "fused": []}
        by_kind: dict = {}
        t_vec = []
        for q in queries:
            pool = 30
            b = index.bm25(q["query"], pool)
            t0 = time.perf_counter()
            v = index.vector(q["query"], pool)
            t_vec.append((time.perf_counter() - t0) * 1000)
            f = fuse([b, v], 15)
            for name, hits in (("bm25", b), ("vector", v), ("fused", f)):
                r = first_rank(index, hits, q["gold"])
                per[name].append(r)
                by_kind.setdefault(q["kind"], {}).setdefault(name, []).append(r)
                if name == "fused" and (r is None or r > 5):
                    misses.setdefault(model, []).append(
                        {"id": q["id"], "query": q["query"], "gold": q["gold"], "rank": r,
                         "got": ranked_sections(index, hits)[:3]})
        results[model] = {
            "all": {k: score(v) for k, v in per.items()},
            "by_kind": {kind: {k: score(v) for k, v in d.items()} for kind, d in by_kind.items()},
            "vector_query_ms_median": round(sorted(t_vec)[len(t_vec) // 2], 2),
        }
    return {"results": results, "misses": misses}


def table(out: dict) -> str:
    lines = ["| model | retriever | queries | recall@3 | recall@5 | MRR |", "|---|---|---|---|---|---|"]
    for model, r in out["results"].items():
        for kind in ["all"] + sorted(r["by_kind"]):
            block = r["all"] if kind == "all" else r["by_kind"][kind]
            for name in ("bm25", "vector", "fused"):
                s = block[name]
                lines.append(f"| {model} | {name} ({kind}) | {s['n']} | {s['recall@3']} | "
                             f"{s['recall@5']} | {s['mrr']} |")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", default="e5,minilm")
    ap.add_argument("--json")
    args = ap.parse_args()
    queries = json.loads(QUERIES.read_text(encoding="utf-8"))["queries"]
    out = run(args.models.split(","), queries)
    print(table(out))
    for model, ms in out["misses"].items():
        print(f"\n{model}: {len(ms)} fused misses at @5")
        for m in ms:
            print(f"  {m['id']} rank={m['rank']} gold={m['gold']} got={m['got']} :: {m['query'][:90]}")
    for model, r in out["results"].items():
        print(f"{model}: vector query median {r['vector_query_ms_median']} ms")
    if args.json:
        Path(args.json).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
