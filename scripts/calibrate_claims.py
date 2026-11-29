"""Calibrate app.explain.claims.THRESHOLD on real textbook chunks (no LLM, no spend).

    python scripts/calibrate_claims.py <data_dir> [--books c08-sci-en c08-sci-ta]

For every chunk sentence (6+ words) it scores:
  exact      the sentence against its own chunk                    (must pass)
  reworded   30% of its words dropped and the rest reordered       (should pass: a paraphrase)
  other      the sentence against another chunk of the same chapter (must fail: wrong source)
  numswap    the sentence with a number changed, own chunk          (must fail via numbers_ok)
and prints the share passing at each threshold, then the highest threshold that keeps
false passes on `other` under 1% with the best `reworded` pass rate.
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.explain.claims import numbers_ok, support_score  # noqa: E402

SPLIT = re.compile(r"(?<=[.!?।])\s+")


def load(data_dir: Path, books: list[str]) -> list[dict]:
    out = []
    for b in books:
        raw = json.loads((data_dir / "book" / b / "chunks.json").read_text(encoding="utf-8"))
        out += raw["chunks"] if isinstance(raw, dict) else raw
    return [c for c in out if c.get("text")]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("data_dir", type=Path)
    ap.add_argument("--books", nargs="+", default=["c08-sci-en", "c08-sci-ta"])
    ap.add_argument("--max", type=int, default=1500)
    args = ap.parse_args()
    rng = random.Random(7)
    chunks = load(args.data_dir, args.books)
    by_chapter: dict = {}
    for c in chunks:
        by_chapter.setdefault((c.get("book_id"), c.get("chapter")), []).append(c)
    rows = {"exact": [], "reworded": [], "other": []}
    numswap_caught = numswap_total = 0
    for c in chunks:
        for sent in SPLIT.split(c["text"]):
            words = sent.split()
            if len(words) < 6:
                continue
            rows["exact"].append(support_score(sent, c["text"]))
            kept = [w for w in words if rng.random() > 0.3]
            rng.shuffle(kept)
            rows["reworded"].append(support_score(" ".join(kept), c["text"]))
            peers = [p for p in by_chapter[(c.get("book_id"), c.get("chapter"))] if p["id"] != c["id"]]
            if peers:
                rows["other"].append(support_score(sent, rng.choice(peers)["text"]))
            nums = re.findall(r"\d+", sent)
            if nums:
                numswap_total += 1
                swapped = sent.replace(nums[0], str(int(nums[0]) + 7), 1)
                numswap_caught += not numbers_ok(swapped, c["text"])
            if len(rows["exact"]) >= args.max:
                break
    print(f"chunks {len(chunks)}, sentences {len(rows['exact'])}, numswap caught "
          f"{numswap_caught}/{numswap_total}")
    best = None
    for t in [x / 100 for x in range(40, 91, 2)]:
        rates = {k: sum(v >= t for v in vals) / len(vals) for k, vals in rows.items()}
        print(f"t={t:.2f}  exact {rates['exact']:.3f}  reworded {rates['reworded']:.3f}  "
              f"other(false pass) {rates['other']:.3f}")
        if rates["other"] <= 0.01 and best is None:
            best = (t, rates)
    if best:
        print(f"lowest threshold with false passes <= 1%: {best[0]:.2f} -> {best[1]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
