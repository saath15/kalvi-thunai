"""Label the gold section for each usable exercise question (one LLM call per unit, cached).

Writes data/eval/gold_<book-id>.json: {question_id: {"section": id | null, "question": text, ...}}.
Labels are then spot-checked by hand (see docs/eval.md). Run with python -I.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

from app.book import llm  # noqa: E402
from app.book.ingest import BOOKS, read_json, write_json  # noqa: E402

SYSTEM = """You label a textbook exercise set. For each question, choose the ONE section of this unit whose text answers it, using the section titles, sub-topic titles and opening text given. If no section answers it (opinion, project, needs outside knowledge), use null.
Return JSON only: {"labels": [{"id": "<question id>", "section": "<section id or null>"}]}"""


def unit_prompt(unit: dict, chunks_by_sec: dict, questions: list[dict]) -> str:
    lines = [f"UNIT {unit['no']}: {unit['title']}", "SECTIONS:"]
    for s in unit["sections"]:
        if s.get("kind") == "summary":
            continue
        subs = []
        for b in s["blocks"]:
            if b.get("subsection") and b["subsection"] not in subs:
                subs.append(b["subsection"])
        opening = " ".join(c["text"] for c in chunks_by_sec.get(s["id"], [])[:1])[:400]
        lines.append(f"- {s['id']}: {s['title']} | sub-topics: {'; '.join(subs[:12])} | {opening}")
    lines.append("QUESTIONS:")
    for q in questions:
        opts = (" Options: " + " / ".join(q["options"])) if q["options"] else ""
        lines.append(f"- {q['id']}: {q['text']}{opts}")
    return "\n".join(lines)


def main(book_id: str) -> None:
    bdir = BOOKS / book_id
    st = read_json(bdir / "structure.json")
    chunks = read_json(bdir / "chunks.json")
    by_sec: dict = {}
    for c in chunks:
        by_sec.setdefault(c["section_id"], []).append(c)
    out = {}
    for unit in st["units"]:
        qs = [q for q in st["exercises"] if q["unit"] == unit["no"] and q["usable"]]
        if not qs or not unit["sections"]:
            continue
        valid = {s["id"] for s in unit["sections"] if s.get("kind") != "summary"}
        res = llm.complete([{"role": "system", "content": SYSTEM},
                            {"role": "user", "content": unit_prompt(unit, by_sec, qs)}],
                           json_mode=True, max_tokens=12000, temperature=0.0, model="gemini")
        labels = {l["id"]: l.get("section") for l in llm.parse_json(res.text).get("labels", [])}
        for q in qs:
            sec = labels.get(q["id"])
            out[q["id"]] = {"section": sec if sec in valid else None, "question": q["text"],
                            "options": q["options"], "part": q["part"], "unit": q["unit"],
                            "printed_page": q["printed_page"], "labelled_by": res.model}
        print(f"unit {unit['no']}: {len(qs)} questions, {sum(1 for q in qs if out[q['id']]['section'])} labelled"
              f"{' (cached)' if res.cached else ''}")
    write_json(ROOT / "data" / "eval" / f"gold_{book_id}.json", out)


if __name__ == "__main__":
    main(sys.argv[1])
