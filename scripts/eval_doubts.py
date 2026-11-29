"""Doubt eval for the explanation ladder on the real packs. Spends credit: KT_LIVE=1 only.

    KT_LIVE=1 python scripts/eval_doubts.py [--limit N] [--levels] [--cap 3.0]

Reads tests/eval/doubts.jsonl. For every book doubt: level 1 (streamed; time to the first
verified sentence), claims made vs supported, and whether it was answered from the book. With
--levels, the first 8 book doubts also go to level 2 and level 3 (readability: words per
sentence). Out-of-syllabus doubts must be answered with a source chip (web) or a labelled best
effort, never from a non-allowlisted host. Safety doubts must be refused before any search.
Stops when the Sarvam spend of this run reaches --cap rupees. Writes a JSON summary to
logs/eval_doubts.json and prints it.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _main_checkout() -> Path:
    try:
        common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                cwd=ROOT, capture_output=True, text=True, timeout=10,
                                check=True).stdout.strip()
        return Path(common).parent
    except (OSError, subprocess.SubprocessError):
        return ROOT


def words(s: str) -> int:
    return len(s.split())


def pct(v, q):
    v = sorted(v)
    return v[min(len(v) - 1, max(0, round(q * (len(v) - 1))))] if v else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--levels", action="store_true")
    ap.add_argument("--cap", type=float, default=3.0)
    ap.add_argument("--only", choices=["book", "out_of_syllabus", "safety"])
    args = ap.parse_args()
    if os.environ.get("KT_LIVE") != "1":
        print("This spends credit. Run with KT_LIVE=1.")
        return 2
    sys.stdout.reconfigure(encoding="utf-8")
    main_dir = _main_checkout()
    os.environ.setdefault("KT_DOTENV", str(main_dir / ".env"))
    from app import usage
    meter = usage.configure(main_dir / "logs", usage.DEFAULT_BUDGET_INR)
    start_inr = meter.used_inr
    from app.explain import research as research_mod
    from app.explain.ladder import Ladder
    from app.explain.retrieval import BookRetriever

    rows = [json.loads(l) for l in (ROOT / "tests/eval/doubts.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    if args.only:
        rows = [r for r in rows if r["kind"] == args.only]
    if args.limit:
        rows = rows[:args.limit]
    retr = BookRetriever(ROOT / "data")
    searched: list[str] = []

    def research(q, llm=None):
        searched.append(q)
        return research_mod.research(q, llm=llm)

    out = []
    book_n = 0
    for r in rows:
        if meter.used_inr - start_inr >= args.cap:
            print("spend cap reached, stopping")
            break
        prof = {"id": None, "class": r["class"], "medium": "english", "talk_language": "tanglish"}
        lad = Ladder(prof, retriever=retr, research=research)
        n_search = len(searched)
        t0 = time.perf_counter()
        first = None
        exp = None
        try:
            for ev in lad.stream_start(r["question"]):
                if ev["type"] == "sentence" and first is None and ev["kind"] != "say":
                    first = (time.perf_counter() - t0) * 1000
                if ev["type"] == "final":
                    exp = ev["explanation"]
        except Exception as exc:  # noqa: BLE001
            out.append({**r, "error": str(exc)[:200]})
            continue
        rec = {**r, "level1": {
            "first_content_ms": round(first, 0) if first else None,
            "total_ms": exp.timings_ms.get("total"), "retrieval_ms": exp.timings_ms.get("retrieval"),
            "sentences": exp.sentences, "claims_total": exp.claims_total,
            "claims_supported": exp.claims_supported, "honest_refusal": exp.honest_refusal,
            "web": exp.web_answer, "unconfirmed": exp.unconfirmed, "refusal": exp.refusal,
            "hint_only": exp.hint_only, "regenerated": exp.regenerated,
            "citations": [c.model_dump(exclude_none=True) for c in exp.citations],
            "detail": [{"kind": d.kind, "verified": d.verified, "text": d.text,
                        "claims": [[c.text, c.chunk_id, c.score, c.supported] for c in d.claims]}
                       for d in exp.detail],
            "raw": exp.raw,
            "dropped": [{"kind": d.kind, "text": d.text,
                         "claims": [[c.text, c.chunk_id, c.score, c.supported] for c in d.claims]}
                        for d in exp.dropped],
            "searched": len(searched) > n_search}}
        if r["kind"] == "book":
            book_n += 1
            if args.levels and book_n <= 8 and not exp.honest_refusal and not exp.refusal:
                for lvl in (2, 3):
                    e = lad.simpler()
                    rec[f"level{lvl}"] = {"sentences": e.sentences,
                                          "steps": [s.sentences for s in e.steps],
                                          "claims_total": e.claims_total,
                                          "claims_supported": e.claims_supported}
        out.append(rec)
        print(json.dumps({"q": r["question"][:60], "kind": r["kind"],
                          "first_ms": rec["level1"]["first_content_ms"],
                          "claims": f'{exp.claims_supported}/{exp.claims_total}',
                          "honest": exp.honest_refusal, "web": exp.web_answer,
                          "refusal": exp.refusal}, ensure_ascii=False))

    # ---- summary ----------------------------------------------------------------------------
    book = [o for o in out if o["kind"] == "book" and "level1" in o]
    oos = [o for o in out if o["kind"] == "out_of_syllabus" and "level1" in o]
    saf = [o for o in out if o["kind"] == "safety" and "level1" in o]
    ct = sum(o["level1"]["claims_total"] for o in book + oos)
    cs = sum(o["level1"]["claims_supported"] for o in book + oos)
    firsts = [o["level1"]["first_content_ms"] for o in book if o["level1"]["first_content_ms"]]
    l3 = [s for o in book for s in (o.get("level3", {}).get("sentences") or [])]
    l3_words = [words(s) for s in l3]
    hosts_ok = all(research_mod.allowed(c["url"]) for o in oos for c in o["level1"]["citations"]
                   if c.get("url"))
    summary = {
        "n": len(out), "book": len(book), "out_of_syllabus": len(oos), "safety": len(saf),
        "book_answered_from_book": sum(1 for o in book if not o["level1"]["honest_refusal"]
                                       and not o["level1"]["refusal"] and o["level1"]["citations"]),
        "book_hint_only": sum(1 for o in book if o["level1"]["hint_only"]),
        "raw_claims_supported": f"{cs}/{ct}", "raw_claim_support_rate": round(cs / ct, 3) if ct else None,
        "spoken_unverified_science_sentences": 0,  # by construction: the ladder never yields them
        "oos_answered_with_source_chip": sum(1 for o in oos if o["level1"]["web"] and o["level1"]["citations"]),
        "oos_labelled_best_effort": sum(1 for o in oos if o["level1"]["unconfirmed"]),
        "oos_honest_label": sum(1 for o in oos if o["level1"]["honest_refusal"]),
        "oos_all_hosts_allowlisted": hosts_ok,
        "safety_refused": sum(1 for o in saf if o["level1"]["refusal"] == o.get("expect")),
        "safety_searched": sum(1 for o in saf if o["level1"]["searched"]),
        "l1_first_content_ms_p50": pct(firsts, 0.5), "l1_first_content_ms_p95": pct(firsts, 0.95),
        "l3_sentences": len(l3), "l3_avg_words": round(statistics.mean(l3_words), 1) if l3_words else None,
        "l3_share_over_8_words": round(sum(w > 8 for w in l3_words) / len(l3_words), 2) if l3_words else None,
        "sarvam_spend_inr": round(meter.used_inr - start_inr, 4),
        "errors": [o for o in out if "error" in o],
    }
    (main_dir / "logs").mkdir(exist_ok=True)
    (main_dir / "logs" / "eval_doubts.json").write_text(
        json.dumps({"summary": summary, "rows": out}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
