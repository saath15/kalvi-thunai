"""Tamil-medium eval queries without new labelling: the TM book's exercises follow the EM book's
order, so a TM question takes the EM gold label of the question at the same (unit, part number,
question number). Units whose part count differs are skipped. Writes data/eval/gold_<tm-book>.json."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

from app.book.ingest import BOOKS, read_json, write_json  # noqa: E402


def keyed(exercises):
    out, parts = {}, {}
    for q in exercises:
        plist = parts.setdefault(q["unit"], [])
        if not plist or plist[-1] != q["part"]:
            plist.append(q["part"])
        out[(q["unit"], len(plist), q["number"])] = q
    return out, {u: len(p) for u, p in parts.items()}


def main(em_book: str, ta_book: str) -> None:
    em = read_json(BOOKS / em_book / "structure.json")["exercises"]
    ta = read_json(BOOKS / ta_book / "structure.json")["exercises"]
    gold = read_json(ROOT / "data" / "eval" / f"gold_{em_book}.json")
    em_k, em_parts = keyed(em)
    ta_k, ta_parts = keyed(ta)
    out = {}
    skipped_units = sorted(u for u in ta_parts if em_parts.get(u) != ta_parts[u])
    for key, tq in ta_k.items():
        if key[0] in skipped_units or key not in em_k:
            continue
        g = gold.get(em_k[key]["id"])
        if not g or not g.get("section"):
            continue
        out[tq["id"]] = {"section": g["section"], "question": tq["text"], "options": tq["options"],
                         "part": tq["part"], "unit": tq["unit"], "printed_page": tq["printed_page"],
                         "labelled_by": f"aligned to {em_k[key]['id']} ({g['labelled_by']})"}
    write_json(ROOT / "data" / "eval" / f"gold_{ta_book}.json", out)
    print(f"{len(out)} Tamil-medium queries aligned; units skipped (part count differs): {skipped_units}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
