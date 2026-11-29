"""Parse the exercise questions out of the textbook PDFs (offline, no LLM).

    python -E -P scripts/extract_exercises.py [--source <folder with the PDFs and MANIFEST.json>]

Run it isolated (-E -P): the PDFs are only read. Writes data/exercises/<book_id>.json and prints
one summary line per book (questions, MCQs with 4 options, problems that need a person).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.book.exercises import EXERCISES_DIR, build_all  # noqa: E402


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=str(ROOT / "data" / "source"))
    args = ap.parse_args()
    for row in build_all(Path(args.source), EXERCISES_DIR):
        print(json.dumps(row, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
