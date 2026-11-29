"""Print a reviewable outline of a built book (data/book/<id>/structure.json) for spot checks."""

import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parent.parent
bid = sys.argv[1]
full = "--full" in sys.argv
s = json.loads((ROOT / "data" / "book" / bid / "structure.json").read_text(encoding="utf-8"))
for u in s["units"]:
    print(f"UNIT {u['no']} {u['title']} (p{u['printed_page']})")
    for sec in u["sections"]:
        types = {}
        for b in sec["blocks"]:
            types[b["type"]] = types.get(b["type"], 0) + 1
        words = sum(len(b["text"].split()) for b in sec["blocks"])
        print(f"  {sec['id']:14s} p{sec['printed_page']} {sec['title'][:50]:50s} {words:5d}w {types}")
        if full:
            for b in sec["blocks"]:
                print(f"      [{b['type']}] p{b['printed_page']} sub={b.get('subsection')} :: {b['text'][:160]}")
print("glossary", len(s["glossary"]))
for g in s["glossary"][:200 if full else 8]:
    print("   ", g)
ex = s["exercises"]
print("exercises", len(ex), "usable", sum(e["usable"] for e in ex))
for e in ex[:400 if full else 10]:
    print("   ", e["id"], e["usable"], "|", e["part"][:30], "|", e["text"][:100], e["options"][:4])
