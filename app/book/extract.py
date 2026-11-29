"""PDF extraction with PyMuPDF only (untrusted input: text, drawings and tables are read,
nothing embedded is executed).

One dict per page:
  index      0-based PDF page
  printed    printed page number (None on unnumbered front matter), printed_inferred flag
  lines      [{text, size, bold, font, bbox, x0, y0}] in raw order
  images     image block bboxes (lines inside them are figure labels)
  boxes      filled+stroked rectangles (activity / fact boxes)
  tables     [{bbox, rows}] from page.find_tables()
  tamil_ratio, tamil_garble  quality signals for the Doc AI fallback
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import fitz  # PyMuPDF

from .translit import tamil_ratio

_NUM = re.compile(r"^\s*(\d{1,3})\s*$")
_BOLD = 1 << 4

# Legacy TAU font glitches seen in the TN books' Tamil text, fixed only where unambiguous.
_TAMIL_FIXES = [
    ("Eோ", "ோ"), ("Eொ", "ொ"), ("�ோ", "ோ"), ("�ொ", "ொ"), ("Eௌ", "ௌ"),
    ("ஙக", "ங்க"), ("ஞச", "ஞ்ச"), ("ணட", "ண்ட"), ("னற", "ன்ற"), ("ளள", "ள்ள"),
]
_TAMIL_RUN = re.compile(r"[஀-௿]+")


_CONS = "க-ஹ"
_SIGNS = "ா-்ௗ"
# Overprinted ("fake bold") glyphs come out doubled: தமிழ்்நநாடு, எட்்டடாாம், பபல்்வவேறு.
_DOUBLE_SIGN = re.compile(rf"([{_SIGNS}])\1+")
_DOUBLE_CONS = re.compile(rf"([{_CONS}])\1(?!்)")


def fix_tamil(text: str) -> str:
    if not re.search(r"[஀-௿]", text):
        return text
    for a, b in _TAMIL_FIXES:
        text = text.replace(a, b)
    if re.search(rf"[{_SIGNS}]{{2}}|்்", text):
        text = _DOUBLE_SIGN.sub(r"\1", text)
        text = _DOUBLE_CONS.sub(r"\1", text)
    return text


def tamil_overprint(text: str) -> float:
    """Share of Tamil words showing doubled-glyph artefacts before repair."""
    words = [w for w in text.split() if re.search(r"[஀-௿]", w)]
    if not words:
        return 0.0
    return sum(1 for w in words if re.search(rf"([{_SIGNS}])\1", w)) / len(words)


def tamil_garble(text: str) -> float:
    """Share of Tamil words that still look broken (Latin letter or U+FFFD glued inside)."""
    words = [w for w in re.findall(r"\S+", text) if re.search(r"[஀-௿]", w)]
    if not words:
        return 0.0
    bad = [w for w in words if re.search(r"[஀-௿][A-Za-z�]|[A-Za-z�][஀-௿]", w)]
    return len(bad) / len(words)


def _clean(text: str) -> str:
    text = text.replace("­", "").replace(" ", " ").replace("\t", " ")
    return re.sub(r"\s+", " ", fix_tamil(text)).strip()


_SUPER = 1  # PyMuPDF span flag: superscript


def join_spans(spans: list[dict]) -> str:
    """A line's text from its spans, with superscripts written as ^ (x^2, 10^-3) so equations
    stay readable. A superscript right after a digit or letter is a power; others (footnote
    marks after a space) are kept as they are."""
    out = ""
    for s in spans:
        text = s.get("text", "")
        if s.get("flags", 0) & _SUPER and text.strip() and out and out[-1].isalnum():
            out += "^" + text.strip() + text[len(text.rstrip()):]  # keep the space after it
        else:
            out += text
    return out


def _line_records(page: "fitz.Page") -> tuple[list[dict], list[list[float]]]:
    lines, images = [], []
    d = page.get_text("dict", flags=fitz.TEXT_PRESERVE_WHITESPACE | fitz.TEXT_MEDIABOX_CLIP)
    for block in d.get("blocks", []):
        if block.get("type") == 1:
            images.append([round(v, 1) for v in block["bbox"]])
            continue
        for line in block.get("lines", []):
            spans = [s for s in line.get("spans", []) if s.get("text", "").strip()]
            if not spans:
                continue
            text = _clean(join_spans(line["spans"]))
            if not text:
                continue
            main = max(spans, key=lambda s: len(s["text"].strip()))
            lines.append({
                "text": text,
                "size": round(main["size"], 1),
                "bold": bool(main["flags"] & _BOLD) or "bold" in main["font"].lower(),
                "font": main["font"],
                "bbox": [round(v, 1) for v in line["bbox"]],
            })
    return lines, images


def _boxes(page: "fitz.Page") -> list[list[float]]:
    out = []
    W, H = page.rect.width, page.rect.height
    for d in page.get_drawings():
        r = d["rect"]
        if d.get("fill") is None or "s" not in (d.get("type") or ""):
            continue
        if r.width < 120 or r.height < 40 or r.width > 0.9 * W or r.height > 0.95 * H:
            continue
        out.append([round(v, 1) for v in r])
    return out


def _tables(page: "fitz.Page") -> list[dict]:
    try:
        found = page.find_tables()
    except Exception:  # table finder is heuristic; a failure just means no tables
        return []
    out = []
    for t in found.tables:
        rows = [[_clean(c or "") for c in row] for row in t.extract()]
        rows = [r for r in rows if any(r)]
        if len(rows) >= 2 and t.col_count >= 2:
            out.append({"bbox": [round(v, 1) for v in t.bbox], "rows": rows})
    return out


def _printed_number(lines: list[dict], height: float) -> int | None:
    cands = []
    for ln in lines:
        m = _NUM.match(ln["text"])
        if not m:
            continue
        y0, y1 = ln["bbox"][1], ln["bbox"][3]
        if (y1 < height * 0.08 or y0 > height * 0.88) and ln["size"] >= 7:
            cands.append(int(m.group(1)))
    return cands[0] if cands else None


def extract_pdf(path: Path, *, tables: bool = True) -> dict:
    from .limits import release

    doc = fitz.open(path)
    pages = []
    for i in range(doc.page_count):  # one page at a time; MuPDF's cache is released as we go
        page = doc.load_page(i)
        lines, images = _line_records(page)
        text = "\n".join(ln["text"] for ln in lines)
        pages.append({
            "index": i,
            "width": round(page.rect.width, 1),
            "height": round(page.rect.height, 1),
            "printed": _printed_number(lines, page.rect.height),
            "printed_inferred": False,
            "tamil_ratio": round(tamil_ratio(text), 3),
            "tamil_garble": round(tamil_garble(text), 3),
            "chars": len(text),
            "lines": lines,
            "images": images,
            "boxes": _boxes(page),
            "tables": _tables(page) if tables else [],
        })
        del page
        release()
    doc.close()
    _fill_printed(pages)
    return {"file": path.name, "page_count": len(pages), "pages": pages}


def _fill_printed(pages: list[dict]) -> None:
    """Drop outlier page numbers and infer missing ones from the local dominant offset."""
    offsets = [(p["index"], p["printed"] - p["index"]) for p in pages if p["printed"] is not None]
    if not offsets:
        return
    for p in pages:
        near = [off for idx, off in offsets if abs(idx - p["index"]) <= 6] or [o for _, o in offsets]
        dominant, count = Counter(near).most_common(1)[0]
        if p["printed"] is not None and p["printed"] - p["index"] != dominant and count >= 2:
            p["printed_raw"] = p["printed"]
            p["printed"] = None
        if p["printed"] is None and count >= 2 and p["index"] + dominant >= 1:
            p["printed"] = p["index"] + dominant
            p["printed_inferred"] = True
