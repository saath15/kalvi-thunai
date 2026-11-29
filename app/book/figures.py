"""Page figures cropped from the textbook PDFs: data/figures/<book_id>/<page>-<n>.webp.

Pictures (embedded images) and vector drawings are found per page, merged where they overlap,
and rendered at 2x into WebP. Decorations are skipped: images repeated on many pages (headers,
borders), boxes in the top or bottom margin, anything nearly a whole page, and drawn boxes that
are mostly text (activity panels). `index.json` in each folder lists [{page, n, file, bbox}] by
printed page. Local only and git-ignored, like every other full-book artefact.
"""

from __future__ import annotations

import io
import functools
import json
from collections import Counter
from pathlib import Path
from typing import Optional

from ..config import ROOT

FIGURES_DIR = ROOT / "data" / "figures"
SCALE = 2.0
MIN_SIDE = 40.0         # points
MAX_PAGE_SHARE = 0.85   # of the page area
MARGIN = 0.07           # top and bottom bands that hold headers and footers
REPEATED = 0.25         # an image on more than this share of pages is decoration
TEXT_BOX_CHARS = 350    # a drawn box holding this much text is a text panel, not a figure
LF = "\n"


def _merge(rects: list) -> list:
    import fitz

    rects = [fitz.Rect(r) for r in rects]
    merged = True
    while merged:
        merged = False
        out: list = []
        for r in rects:
            for i, o in enumerate(out):
                if r.intersects(o) or (abs(r.y0 - o.y1) < 6 and r.x0 < o.x1 and o.x0 < r.x1):
                    out[i] = o | r
                    merged = True
                    break
            else:
                out.append(r)
        rects = out
    return rects


def page_figure_rects(page, repeated_xrefs: set) -> list:
    """Figure boxes on one page (PyMuPDF rects), in reading order."""
    import fitz

    area = page.rect.width * page.rect.height
    top, bottom = page.rect.height * MARGIN, page.rect.height * (1 - MARGIN)
    cands = []
    for info in page.get_image_info(xrefs=True):
        if info.get("xref") in repeated_xrefs:
            continue
        cands.append(fitz.Rect(info["bbox"]) & page.rect)
    try:
        drawings = page.cluster_drawings()
    except Exception:  # older PyMuPDF or a broken drawing list
        drawings = []
    for r in drawings:
        r = fitz.Rect(r) & page.rect
        if len(page.get_textbox(r).strip()) >= TEXT_BOX_CHARS:
            continue  # a panel of text drawn with a border
        cands.append(r)
    out = []
    for r in _merge([c for c in cands if not c.is_empty]):
        if r.width < MIN_SIDE or r.height < MIN_SIDE:
            continue
        if r.width * r.height > MAX_PAGE_SHARE * area:
            continue
        if r.y1 <= top or r.y0 >= bottom:
            continue
        out.append(r)
    return sorted(out, key=lambda r: (round(r.y0 / 20), r.x0))


def _save_webp(pix, path: Path) -> None:
    from PIL import Image

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with Image.open(io.BytesIO(pix.tobytes("png"))) as img:
        img.save(tmp, "WEBP", quality=80, method=4)
    tmp.replace(path)


def extract_figures(pdf: Path, book_id: str, printed: dict[int, Optional[int]],
                    out_dir: Path = FIGURES_DIR, log=print) -> dict:
    """Crop every page's figures. `printed` maps a PDF page index to its printed page number."""
    import fitz

    from .limits import release

    doc = fitz.open(str(pdf))
    counts: Counter = Counter()
    for index in range(doc.page_count):
        try:
            counts.update({i.get("xref") for i in doc.load_page(index).get_image_info(xrefs=True)})
        except Exception:
            continue
        release()
    repeated = {x for x, n in counts.items() if x and n > REPEATED * max(1, len(doc))}
    folder = Path(out_dir) / book_id
    entries, problems = [], []
    for index in range(doc.page_count):
        number = printed.get(index)
        if number is None:
            continue  # cover, contents and unnumbered pages
        page = doc.load_page(index)
        try:
            rects = page_figure_rects(page, repeated)
        except Exception as exc:
            problems.append({"page_index": index, "error": type(exc).__name__})
            continue
        for n, r in enumerate(rects, 1):
            name = f"{number}-{n}.webp"
            path = folder / name
            if not path.exists():
                try:
                    pix = page.get_pixmap(matrix=fitz.Matrix(SCALE, SCALE), clip=r, alpha=False)
                    _save_webp(pix, path)
                    del pix  # one figure image in memory at a time
                except Exception as exc:
                    problems.append({"page": number, "n": n, "error": type(exc).__name__})
                    continue
            entries.append({"page": number, "n": n, "file": name,
                            "bbox": [round(v, 1) for v in (r.x0, r.y0, r.x1, r.y1)]})
        del page
        release()
    doc.close()
    folder.mkdir(parents=True, exist_ok=True)
    doc_out = {"book_id": book_id, "figures": entries, "problems": problems}
    with (folder / "index.json").open("w", encoding="utf-8", newline=LF) as fh:
        fh.write(json.dumps(doc_out, ensure_ascii=False))
    log(f"{book_id}: {len(entries)} figures on {len({e['page'] for e in entries})} pages")
    return doc_out


def figures_for(book_id: str, page: int, root: Path = FIGURES_DIR) -> list[dict]:
    """[{page, n, file}] for one printed page; [] when the figures are not built here."""
    path = Path(root) / book_id / "index.json"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [{"page": f["page"], "n": f["n"], "file": f["file"]} for f in doc.get("figures", [])
            if f["page"] == int(page) and not is_code_square(Path(root) / book_id / str(f["file"]))]


@functools.lru_cache(maxsize=20000)
def is_code_square(path: Path) -> bool:
    """A QR code (the books print one on many pages): square, black and white only, a lot of both.
    It is not a figure a student can learn from, so it is never shown as one."""
    try:
        from PIL import Image

        with Image.open(path) as image:
            width, height = image.size
            if not 0.8 <= width / max(1, height) <= 1.25:
                return False
            small = image.convert("RGB").resize((96, 96), Image.NEAREST)
            pixels = list(small.getdata())  # 9,216 pixels
    except Exception:  # noqa: BLE001 - an unreadable file is left to the file route to refuse
        return False
    grey = sum(1 for r, g, b in pixels if max(r, g, b) - min(r, g, b) < 40) / len(pixels)
    dark = sum(1 for r, g, b in pixels if r + g + b < 240) / len(pixels)
    light = sum(1 for r, g, b in pixels if r + g + b > 600) / len(pixels)
    return grey > 0.97 and dark + light > 0.7 and 0.28 <= dark <= 0.7 and light >= 0.2


def figure_url(book_id: str, file: str) -> str:
    return f"/api/figures/{book_id}/{file}"


def card_figures(wanted: list[tuple], data_dir: Optional[Path] = None, limit: int = 4) -> list[dict]:
    """[{url, page}] for (class, medium, page) triples, science books, first match per page."""
    from .booktree import BookTree

    if not wanted:
        return []
    root = Path(data_dir or ROOT / "data")
    tree = BookTree(root)
    out: list[dict] = []
    seen = set()
    for klass, medium, page in wanted:
        if not klass or (klass, page) in seen:
            continue
        seen.add((klass, page))
        for book in tree.books_for(int(klass), medium or "en"):
            found = figures_for(book["book_id"], int(page), root / "figures")
            out += [{"url": figure_url(book["book_id"], f["file"]), "page": f["page"]} for f in found]
            if found:
                break
    return out[:limit]
