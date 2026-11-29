"""Admin CLI for the book brain (owner only; there is no upload endpoint).

  python -I -m app.book ingest <pdf> --class 6 --medium en --term 1 [--source ...] [--force]
  python -I -m app.book reindex            merge every ingested book into data/index/
  python -I -m app.book packs [--book ID]  compile topic packs (LLM, cached) -> data/packs, topics.json
  python -I -m app.book eval [--json out]  retrieval eval (full index and packs-only)
  python -I -m app.book status             books, counts, index and pack state

Run with `python -I` (isolated mode): PDFs are untrusted input.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def _configure_usage() -> None:
    """Offline builds log Sarvam spend to the same meter (logs/usage.jsonl) as the app."""
    try:
        from .. import usage
        from ..config import load_settings

        s = load_settings()
        import os
        from pathlib import Path

        log_dir = Path(os.environ.get("KT_USAGE_DIR") or s.log_dir)  # the main checkout's logs/
        usage.configure(log_dir, getattr(s, "sarvam_budget_inr", usage.DEFAULT_BUDGET_INR))
    except Exception:
        pass


def main(argv=None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    from . import llm

    llm.allow_gemini_for_book_build()  # textbook text only; never in the running server
    ap = argparse.ArgumentParser(prog="python -m app.book")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("ingest")
    p.add_argument("pdf")
    p.add_argument("--class", dest="klass", type=int, required=True, choices=range(6, 11))
    p.add_argument("--medium", required=True, choices=["en", "ta"])
    p.add_argument("--term", type=int, choices=[1, 2, 3])
    p.add_argument("--source", default="provided by the owner")
    p.add_argument("--source-url")
    p.add_argument("--force", action="store_true")
    p.add_argument("--docai-pages", type=int, default=0,
                   help="allow Sarvam Doc AI (paid) on at most N garbled Tamil pages")
    p.add_argument("--no-reindex", action="store_true")
    r = sub.add_parser("reindex")
    r.add_argument("--models", default="e5,minilm")
    k = sub.add_parser("packs")
    k.add_argument("--book")
    k.add_argument("--limit", type=int)
    k.add_argument("--no-stories", action="store_true")
    k.add_argument("--model", default="gemini",
                   choices=["gemini", "sarvam", "sarvam:sarvam-105b", "sarvam:sarvam-105b-conversations"],
                   help="gemini for bulk builds; sarvam only for the demo topics (costs credit)")
    k.add_argument("--sections", help="comma-separated section ids to (re)compile")
    k.add_argument("--workers", type=int, default=4)
    k.add_argument("--revalidate", action="store_true",
                   help="rebuild packs from cached LLM outputs under the current contract (no spend)")
    s2 = sub.add_parser("stories")
    s2.add_argument("--sections", help="comma-separated section ids (default: the demo topics)")
    s2.add_argument("--classes", default="8,9")
    s2.add_argument("--n", type=int, default=10)
    s2.add_argument("--cap", type=float, default=3.0)
    s2.add_argument("--model", default="sarvam:sarvam-105b-conversations")
    e = sub.add_parser("eval")
    e.add_argument("--json")
    e.add_argument("--models", default="e5,minilm")
    sub.add_parser("status")
    args = ap.parse_args(argv)
    _configure_usage()

    if args.cmd == "ingest":
        from .ingest import ingest

        st = ingest(Path(args.pdf), klass=args.klass, medium=args.medium, term=args.term,
                    source=args.source, source_url=args.source_url, force=args.force,
                    docai_pages=args.docai_pages)
        if st.get("state") != "ingested":
            return 2
        if not args.no_reindex:
            from .build import reindex

            reindex()
        return 0
    if args.cmd == "reindex":
        from .build import reindex

        print(json.dumps(reindex(models=args.models.split(",")), indent=1))
        return 0
    if args.cmd == "stories":
        from .compile import compile_stories, demo_topics

        ids = args.sections.split(",") if args.sections else demo_topics(
            tuple(int(x) for x in args.classes.split(",")), args.n)
        print(json.dumps(compile_stories(ids, model=args.model, cap_inr=args.cap), indent=1,
                         ensure_ascii=False))
        return 0
    if args.cmd == "packs" and args.revalidate:
        from .compile import revalidate_from_cache

        print(json.dumps(revalidate_from_cache(book=args.book), indent=1, ensure_ascii=False))
        return 0
    if args.cmd == "packs":
        from .compile import compile_all

        print(json.dumps(compile_all(book=args.book, limit=args.limit, stories=False,
                                     model=args.model, workers=args.workers,
                                     sections=args.sections.split(",") if args.sections else None),
                         indent=1, ensure_ascii=False))
        return 0
    if args.cmd == "eval":
        from .evaluate import main as eval_main

        return eval_main(models=args.models.split(","), json_out=args.json)
    if args.cmd == "status":
        from .admin import status

        print(json.dumps(status(), indent=1, ensure_ascii=False))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
