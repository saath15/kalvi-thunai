"""Calibrate the out-of-syllabus gate: top cosine of in-book queries (the eval queries) versus
questions no science book of these classes answers. Prints distributions and a suggestion."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

from app.book import evaluate  # noqa: E402
from app.book.doubt import is_confident  # noqa: E402
from app.book.index import BookIndex, PackIndex  # noqa: E402

OUT = [
    "who won the cricket world cup in 2011", "how do I make chicken biryani at home",
    "what is the capital city of France", "who wrote Thirukkural", "explain the stock market",
    "best mobile phone under 15000", "how to solve quadratic equations", "who is the prime minister",
    "Vijay new movie release date", "how to learn guitar fast", "what is the GST rate on gold",
    "naalaikku leave-a school-ku", "biryani eppadi seiyradhu", "cricket score enna",
    "Chennai to Madurai train timing", "French revolution causes", "derivative of x squared",
    "how to write a love letter", "black hole event horizon radius formula", "Python programming tutorial",
]


def stats(idx, queries):
    cos = []
    for q in queries:
        hits = idx.hybrid(q, k=4)
        cos.append(max((h.via.get("cos", 0) for h in hits[:3]), default=0))
    return sorted(cos)


def main():
    for name, idx in (("full", BookIndex(ROOT / "data" / "index")), ("packs-only", PackIndex(ROOT / "data" / "packs"))):
        inq = [q["query"] for q in evaluate.load_queries() if q["kind"] == "tanglish"]
        inq += [q["query"] for q in evaluate.load_queries() if q["kind"] == "exercise"][::10]
        a, b = stats(idx, inq), stats(idx, OUT)
        pct = lambda xs, p: xs[int(p * (len(xs) - 1))]  # noqa: E731
        print(name, "in-book top cos p05/p10/p50:", [round(pct(a, p), 3) for p in (0.05, 0.1, 0.5)],
              "| out-of-book p50/p90/max:", [round(pct(b, p), 3) for p in (0.5, 0.9, 1.0)])
        ok_in = sum(is_confident(idx, q, idx.hybrid(q, k=4)) for q in inq)
        ok_out = sum(not is_confident(idx, q, idx.hybrid(q, k=4)) for q in OUT)
        print(f"  gate with current thresholds: in-book accepted {ok_in}/{len(inq)}, out-of-book rejected {ok_out}/{len(OUT)}")


if __name__ == "__main__":
    main()
