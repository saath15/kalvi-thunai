"""Admin-only, idempotent, per-book ingest: verify -> extract -> structure -> chunk.

One command per subject and class (every book of it in data/source/MANIFEST.json):

    python -E -P -m app.book.ingest --subject maths --class 9 [--medium en] [--source DIR]

does, for each matching PDF: verify the title page, extract the text (superscripts as ^), the
units and sections with printed pages, the exercises (app/book/exercises.py), the page figures
(app/book/figures.py, data/figures/), then rebuilds data/booktree.json (titles and pages only,
committed) and the local search index. No LLM calls. Re-running changes nothing for a PDF whose
SHA-256 is unchanged. (-E -P: isolated from the environment and the current folder, as for any
parsing of downloaded files; never run it from inside the download folder.)

Per-book work lives in data/book/<book-id>/ (git-ignored: it holds full book text) and is
re-used when the PDF's SHA-256 has not changed. data/source/MANIFEST.json (committed) records
every book offered for ingest, verified or not. Merging all books into one search index is
`reindex` (app.book.build), and topic packs are `packs` (app.book.compile).
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from ..config import ROOT
from .chunk import chunk_book

DATA = ROOT / "data"
SOURCE = DATA / "source"
BOOKS = DATA / "book"
MANIFEST = SOURCE / "MANIFEST.json"
PIPELINE_VERSION = 8  # 4: subjects, superscripts as ^, exercises, figures; 5: the space after a superscript; 6: maths, social, english and tamil units (subjects.py); 7: their openers re-tuned on every book; 8: exercise headings kept in the text
EXTRACT_VERSION = 5  # the extraction itself: a cached extract.json of this version is re-used

SUBJECTS = {"science": "sci", "maths": "mat", "social": "soc", "english": "eng", "tamil": "tam"}
SUBJECT_NAMES = {"science": "Science", "maths": "Maths", "social": "Social Science",
                 "english": "English", "tamil": "Tamil"}
SUBJECT_WORDS = {
    "science": (r"\bSCIENCE\b", "அறிவியல்"),
    "maths": (r"\bMATHEMATICS\b|\bMATHS\b", "கணிதம்"),
    "social": (r"\bSOCIAL\s+SCIENCE\b", "சமூக அறிவியல்"),
    "english": (r"\bENGLISH\b", "ஆங்கிலம்"),
    "tamil": (r"\bTAMIL\b", "தமிழ்"),
}
SUBJECT_ALIASES = {"math": "maths", "mathematics": "maths", "social science": "social",
                   "social_science": "social", "sst": "social", "sci": "science"}


def subject_key(value: str) -> str:
    v = str(value or "science").strip().lower()
    v = SUBJECT_ALIASES.get(v, v)
    if v not in SUBJECTS:
        raise ValueError(f"unknown subject {value!r}: one of {', '.join(SUBJECTS)}")
    return v

CLASS_WORDS = {6: "SIX", 7: "SEVEN", 8: "EIGHT", 9: "NINE", 10: "TEN"}
CLASS_WORDS_TA = {6: "ஆறாம்", 7: "ஏழாம்", 8: "எட்டாம்", 9: "ஒன்பதாம்", 10: "பத்தாம்"}
TERM_WORDS_TA = {1: ("முதல்", "I"), 2: ("இரண்டாம்", "II"), 3: ("மூன்றாம்", "III")}
TERM_WORDS = {1: "I", 2: "II", 3: "III"}


def book_id(klass: int, medium: str, term: Optional[int], subject: str = "sci") -> str:
    code = SUBJECTS.get(subject, subject)  # "maths" or its code "mat"
    return f"c{klass:02d}-{code}-{medium}" + (f"-t{term}" if term else "")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


# ---- verification -------------------------------------------------------------------------

def verify_title_pages(pdf: Path, klass: int, term: Optional[int], medium: str,
                       subject: str = "science") -> dict:
    """Check the first pages carry the Government of Tamil Nadu / SCERT title page."""
    import fitz

    from .extract import fix_tamil
    from .translit import tamil_ratio

    doc = fitz.open(pdf)
    text = "\n".join(doc[i].get_text() for i in range(min(4, doc.page_count)))
    flat = fix_tamil(re.sub(r"\s+", " ", text))
    # Some Tamil-medium covers use a broken font map ("தமிழ்Fோடு", "ஆ்றோம்" for தமிழ்நாடு, ஆறாம்)
    # or spaced letters ("ம ா நி ல க்"); the checks also look at a normalised copy.
    alt = re.sub(r"(?<=[அ-ஔா-ௌ])்", "", flat.replace("Fோ", "நா").replace("ோ", "ா"))
    flat = f"{flat} | {alt} | {re.sub(r'(?<=[஀-௿]) (?=[஀-௿])', '', flat)}"
    # language of the body must match the medium label (an EM file must be English)
    sample = [tamil_ratio(doc[i].get_text()) for i in range(min(10, doc.page_count), min(40, doc.page_count))]
    body_ta = sorted(sample)[len(sample) // 2] if sample else 0.0
    checks = {
        "government_of_tamil_nadu": bool(re.search(r"government\s+of\s+tamil\s*nadu", flat, re.I)
                                         or "தமிழ்நாடு அரசு" in flat),
        "scert": bool(re.search(r"SCERT|State Council of Educational Research", flat, re.I)
                      or re.search(r"கல்வியியல்\s*ஆராய்ச்சி|ஆராய்ச்சி\s*மற்றும்\s*பயிற்சி", flat)),
        "class": bool(re.search(rf"STANDARD\s+{CLASS_WORDS.get(klass, '')}\b", flat, re.I)
                      or re.search(rf"\b(class|std\.?)\s*{klass}\b", flat, re.I)
                      or re.search(rf"{klass}(st|nd|rd|th)[_\s-]*(std|class)", flat, re.I)  # "6th_Std_..."
                      or CLASS_WORDS_TA.get(klass, "@@") in flat
                      or CLASS_WORDS_TA.get(klass, "@@") in flat.replace("நா", "ா")),  # legacy overprint: ஆறநாம்
        "term": True if not term else bool(
            re.search(rf"TERM\s*[-–_]?\s*({TERM_WORDS[term]}|{term})\b", flat, re.I)
            or re.search(rf"பருவம்\s*[-–]?\s*({TERM_WORDS_TA[term][1]}|{term})\b", flat)
            or f"{TERM_WORDS_TA[term][0]} பருவம்" in flat
            # legacy overprint on the cover: "இரண்ாம் பருவம்", "மூன்றாம் ்பருவம்"
            or re.search(rf"{TERM_WORDS_TA[term][0][:3]}\S*\s+்?\S?ருவம்", flat)),
        # language books are written in their own language whatever the medium
        "language_matches_medium": True if subject in ("english", "tamil") else
        ((body_ta < 0.2) if medium == "en" else (body_ta > 0.6)),
        "subject": bool(re.search(SUBJECT_WORDS[subject][0], flat, re.I) or SUBJECT_WORDS[subject][1] in flat),
    }
    first = (re.search(r"First\s+Edition\s*[-–]?\s*(\d{4})", flat, re.I)
             or re.search(r"முதல்\s*பதிப்பு\s*[-–]?\s*(\d{4})", flat))
    revised = (re.search(r"Revised\s+Edition\s*[-–]?\s*([\d,\s]+\d{4})", flat, re.I)
               or re.search(r"திருத்திய\s*பதிப்பு\s*[-–]?\s*([\d,\s]+\d{4})", flat))
    reprint = (re.search(r"Reprint\s*[-–]?\s*([\d,\s]+\d{4})", flat, re.I)
               or re.search(r"மறுபதிப்பு\s*[-–]?\s*([\d,\s]+\d{4})", flat))
    edition = {
        "first_edition": first.group(1) if first else None,
        "revised_editions": [y for y in re.findall(r"\d{4}", revised.group(1))] if revised else [],
        "reprints": [y for y in re.findall(r"\d{4}", reprint.group(1))] if reprint else [],
        "scert_copyright": (re.search(r"SCERT\s*(\d{4})", flat) or [None, None])[1],
    }
    edition["latest_year"] = max([int(y) for y in [edition["first_edition"] or 0,
                                                   *edition["revised_editions"], *edition["reprints"]]
                                  if y] or [0]) or None
    # A term volume's cover lists every subject in it, so the subject comes from the file name or
    # MANIFEST.json; the cover's subject word is recorded, not required.
    core = all(v for k, v in checks.items() if k not in ("subject", "scert"))
    partial = not checks["scert"] or (edition["first_edition"] or edition["scert_copyright"]) is None
    ok = core  # a file without its copyright page (seen in one term volume) is ingested, marked partial
    return {"verified": ok, "partial": partial, "checks": checks, "edition": edition, "page_count": doc.page_count,
            "body_tamil_ratio": round(body_ta, 3)}


def update_manifest(entry: dict) -> None:
    man = read_json(MANIFEST, {"note": "Books offered for ingest. PDFs are git-ignored; this file "
                                       "records where each came from and how it was verified.",
                               "books": []})
    man["books"] = [b for b in man["books"] if b["id"] != entry["id"]] + [entry]
    man["books"].sort(key=lambda b: b["id"])
    write_json(MANIFEST, man)


# ---- pipeline -----------------------------------------------------------------------------

def ingest(pdf: Path, *, klass: int, medium: str, term: Optional[int], source: str,
           source_url: Optional[str] = None, force: bool = False, docai_pages: int = 0,
           log=print, subject: str = "science", books_dir: Optional[Path] = None,
           manifest: bool = True) -> dict:
    """docai_pages > 0 allows Sarvam Doc AI (paid) on at most that many garbled pages."""
    from .extract import extract_pdf
    from .structure import build_structure

    pdf = Path(pdf).resolve()
    subject = subject_key(subject)
    bid = book_id(klass, medium, term, subject)
    bdir = (books_dir or BOOKS) / bid
    _update_manifest = update_manifest if manifest else (lambda entry: None)
    digest = sha256(pdf)
    status = read_json(bdir / "status.json", {}) or {}
    if (not force and status.get("sha256") == digest and status.get("pipeline") == PIPELINE_VERSION
            and status.get("state") == "ingested"):
        log(f"{bid}: unchanged (sha256 {digest[:12]}), nothing to do")
        return status
    ver = verify_title_pages(pdf, klass, term, medium, subject)
    entry = {
        "id": bid, "filename": pdf.name, "class": klass, "medium": medium, "term": term,
        "subject": subject, "source": source, "source_url": source_url,
        "sha256": digest, "bytes": pdf.stat().st_size, "page_count": ver["page_count"],
        "edition": ver["edition"], "verification": {"result": ("verified (no copyright page)" if ver.get("partial") else "verified")
                                                    if ver["verified"] else "failed",
                                                    "checks": ver["checks"],
                                                    "body_tamil_ratio": ver["body_tamil_ratio"]},
        "ingest_date": now()[:10],
    }
    if not ver["verified"]:
        entry["ingested"] = False
        _update_manifest(entry)
        status = {"id": bid, "state": "failed", "reason": f"title page check failed: {ver['checks']}",
                  "sha256": digest, "updated_at": now()}
        write_json(bdir / "status.json", status)
        log(f"{bid}: NOT ingested, title page did not verify: {ver['checks']}")
        return status
    log(f"{bid}: verified ({ver['edition']}) - extracting {ver['page_count']} pages")
    extracted = read_json(bdir / "extract.json")
    if not extracted or extracted.get("sha256") != digest or extracted.get("pipeline") != EXTRACT_VERSION:
        extracted = extract_pdf(pdf)
        extracted["sha256"] = digest
        extracted["pipeline"] = EXTRACT_VERSION
        write_json(bdir / "extract.json", extracted)
    from .extract import fix_tamil, tamil_overprint

    overprint_pages = 0
    for p in extracted["pages"]:  # repairs are idempotent: re-apply to cached extractions too
        raw_text = " ".join(ln["text"] for ln in p["lines"])
        if tamil_overprint(raw_text) > 0.05:
            overprint_pages += 1
        for ln in p["lines"]:
            ln["text"] = fix_tamil(ln["text"])
    garbled = [p["index"] for p in extracted["pages"]
               if p["tamil_ratio"] > 0.2 and (p["tamil_garble"] > 0.08)]
    if medium == "ta":
        garbled += [p["index"] for p in extracted["pages"]
                    if p["chars"] > 300 and p["tamil_ratio"] < 0.3 and p["index"] not in garbled]
    docai_cap = docai_pages
    docai_pages = {}
    if garbled and docai_cap > 0:
        from .docai import parse_pages

        pick = sorted(garbled)[:docai_cap]
        log(f"{bid}: {len(garbled)} pages with garbled Tamil; sending {len(pick)} to Sarvam Doc AI (cached)")
        docai_pages = parse_pages(pdf, pick, log=log)
    elif garbled:
        log(f"{bid}: {len(garbled)} pages still look garbled after repair; Doc AI not allowed "
            f"(pass --docai-pages N to spend on them)")
    from .subjects import build_subject_structure

    if subject == "science":
        structure = build_structure(extracted, klass=klass, term=term, medium=medium, book_id=bid)
        # Some science books open their units with a big number and no "Unit" line (Class 10,
        # Class 9 Tamil medium): read by opener pages when that finds clearly more units.
        other = build_subject_structure(extracted, klass=klass, term=term, medium=medium, book_id=bid,
                                        subject="science")
        if len(other["units"]) >= max(3, 1.5 * len(structure["units"])):
            log(f"{bid}: {len(structure['units'])} units by the Unit lines, {len(other['units'])} by opener "
                f"pages; using the opener pages")
            other["glossary"], other["exercises"] = structure["glossary"], structure["exercises"]
            other["glossary_en"] = structure.get("glossary_en", [])
            structure = other
    else:  # maths, social, english, tamil open their units differently (app/book/subjects.py)
        structure = build_subject_structure(extracted, klass=klass, term=term, medium=medium, book_id=bid,
                                            subject=subject)
    structure["docai_pages"] = sorted(docai_pages)
    structure["subject"] = subject
    write_json(bdir / "structure.json", structure)
    sections = [s for u in structure["units"] for s in u["sections"]]
    chunks = chunk_book([s for s in sections if s.get("kind") != "summary"], klass=klass,
                        subject=subject, medium=medium)
    by_index = {p["index"]: p for p in extracted["pages"]}
    garbled_printed = sorted({by_index[i]["printed"] for i in garbled if by_index[i]["printed"]})
    for c in chunks:
        c["term"] = term
        c["book_id"] = bid
        if set(c.get("printed_pages") or [c["printed_page"]]) & set(garbled_printed):
            c["garbled"] = True  # excluded from retrieval in both index modes
    write_json(bdir / "chunks.json", chunks)
    status = {
        "id": bid, "state": "ingested", "sha256": digest, "pipeline": PIPELINE_VERSION,
        "class": klass, "medium": medium, "term": term, "subject": subject,
        "title": f"{SUBJECT_NAMES[subject]} Class {klass}"
        + (f" Term {term}" if term else "") + (" (English medium)" if medium == "en" else " (Tamil medium)"),
        "pages": extracted["page_count"], "units": len(structure["units"]), "sections": len(sections),
        "chunks": len(chunks), "glossary_terms": len(structure["glossary"]),
        "exercise_questions": len(structure["exercises"]), "docai_pages": len(docai_pages),
        "garbled_pages": len(garbled), "garbled_printed_pages": garbled_printed,
        "garbled_chunks": sum(1 for c in chunks if c.get("garbled")),
        "overprint_repaired_pages": overprint_pages,
        "updated_at": now(),
    }
    write_json(bdir / "status.json", status)
    entry["ingested"] = True
    entry["counts"] = {k: status[k] for k in ("units", "sections", "chunks", "glossary_terms",
                                              "exercise_questions", "garbled_chunks")}
    if garbled_printed:
        entry["garbled_tamil_pages"] = {"printed_pages": garbled_printed,
                                        "note": "partly garbled Tamil text after repair; these chunks "
                                                "are excluded from retrieval; no Doc AI spent"}
    _update_manifest(entry)
    log(f"{bid}: {status['units']} units, {status['sections']} sections, {status['chunks']} chunks, "
        f"{status['glossary_terms']} glossary terms, {status['exercise_questions']} exercise questions")
    return status


def list_book_dirs() -> list[Path]:
    return sorted(p for p in BOOKS.glob("*") if (p / "status.json").exists())


def remove_book(bid: str) -> None:
    shutil.rmtree(BOOKS / bid, ignore_errors=True)


# ---- one command per subject and class ---------------------------------------------------------

def default_source() -> Path:
    """The main checkout's data/source (where the owner puts the PDFs), else this one's."""
    import subprocess

    try:
        common = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
                                cwd=ROOT, capture_output=True, text=True, timeout=10, check=True).stdout.strip()
        main = Path(common).parent / "data" / "source"
        if main.exists():
            return main
    except (OSError, subprocess.SubprocessError):
        pass
    return SOURCE


def _printed_pages(bdir: Path) -> dict[int, Optional[int]]:
    extracted = read_json(bdir / "extract.json", {}) or {}
    return {p["index"]: p.get("printed") for p in extracted.get("pages", [])}


def run(subject: str, klass: Optional[int] = None, *, medium: Optional[str] = None,
        term: Optional[int] = None, source: Optional[Path] = None, force: bool = False,
        figures: bool = True, index: bool = True, models: Optional[list[str]] = None, log=print) -> dict:
    """Ingest every matching book: text, units and pages, exercises, figures; then rebuild
    data/booktree.json and the search index. Idempotent; no LLM calls."""
    from . import booktree, exercises
    from . import figures as figs
    from .limits import bound_process, peak_mb, release

    bound_process()  # 2 threads, below-normal priority (also set again by main before imports)
    subject = subject_key(subject)
    source = Path(source or default_source())
    books = [b for b in exercises.books_in(source) if b.get("subject", "science") == subject
             and (klass is None or b["class"] == klass) and (medium is None or b["medium"] == medium)
             and (term is None or b.get("term") == term)]
    report: dict = {"subject": subject, "class": klass, "source": str(source), "books": [], "problems": []}
    if not books:
        report["problems"].append(f"no {subject} PDF for class {klass or 'any'} in {source}")
        log(report["problems"][-1])
    for b in books:
        pdf = source / b["filename"]
        st = ingest(pdf, klass=b["class"], medium=b["medium"], term=b.get("term"), source="data/source",
                    force=force, subject=subject, manifest=False, log=log)
        row = {"book_id": st.get("id"), "file": b["filename"], "state": st.get("state")}
        if st.get("state") != "ingested":
            report["problems"].append(f"{b['filename']}: {st.get('reason', 'not ingested')}")
            report["books"].append(row)
            continue
        bid = st["id"]
        row.update({k: st.get(k) for k in ("units", "sections", "chunks", "garbled_pages")})
        try:
            ex = exercises.write_book(pdf, {**b, "id": bid, "subject": subject})
            row["exercises"] = {k: ex[k] for k in ("questions", "mcq", "mcq_4_options", "problems")}
            row["exercise_units"] = len(ex["units"])
        except Exception as exc:
            report["problems"].append(f"{bid}: exercises not parsed ({type(exc).__name__})")
        if figures:
            fig_index = figs.FIGURES_DIR / bid / "index.json"
            done = read_json(fig_index, {}) or {}
            if force or done.get("sha256") != st["sha256"]:
                out = figs.extract_figures(pdf, bid, _printed_pages(BOOKS / bid), log=log)
                out["sha256"] = st["sha256"]
                write_json(fig_index, out)
                done = out
            row["figures"] = len(done.get("figures", []))
            if done.get("problems"):
                report["problems"].append(f"{bid}: {len(done['problems'])} figure crops failed")
        row["peak_mb"] = peak_mb()
        report["books"].append(row)
        release(full=True)  # nothing of this book stays in memory for the next one
    tree = booktree.write(DATA)
    report["booktree_books"] = len(booktree.books_from(tree)) if tree.get("classes") else 0
    if index and any(r.get("state") == "ingested" for r in report["books"]):
        from .build import reindex

        meta = reindex(models=models, log=log)
        report["index"] = {k: meta.get(k) for k in ("chunks", "searchable") if k in meta}
    report["peak_mb"] = peak_mb()
    return report


def main(argv: Optional[list[str]] = None) -> int:
    import argparse
    import sys

    from .limits import bound_process

    bound_process()  # before onnxruntime or PyMuPDF start any threads
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    ap = argparse.ArgumentParser(prog="python -E -m app.book.ingest",
                                 description="Ingest one subject's textbooks (no LLM calls, idempotent).")
    ap.add_argument("--subject", required=True, help="science, maths, social, english or tamil")
    ap.add_argument("--class", dest="klass", type=int, choices=range(6, 11))
    ap.add_argument("--medium", choices=["en", "ta"])
    ap.add_argument("--term", type=int, choices=[1, 2, 3])
    ap.add_argument("--source", help="folder with the PDFs and MANIFEST.json (default: the main checkout's)")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--no-figures", action="store_true")
    ap.add_argument("--no-index", action="store_true")
    ap.add_argument("--models", default="e5,minilm")
    args = ap.parse_args(argv)
    report = run(args.subject, args.klass, medium=args.medium, term=args.term,
                 source=Path(args.source) if args.source else None, force=args.force,
                 figures=not args.no_figures, index=not args.no_index, models=args.models.split(","))
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0 if not report["problems"] or report["books"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
