"""The textbooks as a tree (class > subject > unit > section) with pages and titles, so a
question can be answered from an exact place in the book.

`data/booktree.json` holds only titles and page numbers, keyed class -> subject -> unit. It is
built offline from the locally parsed books (`python -m app.book.ingest` rebuilds it) and
committed, so a fresh clone knows every unit, including units with no pack:

    python -m app.book.booktree

At run time the packs give each section its key ideas and terms. A unit's full text comes from
the local parsed books when they are present, and from the packs' checked sentences otherwise.
Subjects with no book yet are listed as "coming soon".
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any, Optional

from ..config import ROOT

DATA_DIR = ROOT / "data"
TREE_FILE = "booktree.json"
SUBJECTS = ("science", "maths", "social", "english", "tamil")
SUBJECT_NAMES = {"science": "Science", "maths": "Maths", "social": "Social Science",
                 "english": "English", "tamil": "Tamil"}
CODES = {"sci": "science", "mat": "maths", "soc": "social", "eng": "english", "tam": "tamil"}
LF = "\n"


def subject_of(book_id: str, declared: Optional[str] = None) -> str:
    if declared in SUBJECTS:
        return declared
    parts = str(book_id).split("-")
    return CODES.get(parts[1], "science") if len(parts) > 1 else "science"


def unit_key(no: int, term: Optional[int]) -> str:
    return f"t{term}.{no}" if term else str(no)


def build(data_dir: Path = DATA_DIR) -> dict:
    """Read every parsed book's structure and keep its table of contents (titles and pages)."""
    classes: dict[str, dict] = {}
    for path in sorted((Path(data_dir) / "book").glob("*/structure.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        subject = subject_of(doc["book_id"], doc.get("subject"))
        term, medium = doc.get("term"), doc.get("medium", "en")
        units = {}
        for unit in doc.get("units", []):
            if unit.get("printed_page") is None:  # the contents page parses as a unit of its own
                continue
            units[unit_key(int(unit["no"]), term)] = {
                "no": int(unit["no"]), "term": term, "book_id": doc["book_id"],
                "title": " ".join(str(unit["title"]).split()), "page": unit["printed_page"],
                "sections": [{"id": s["id"], "no": str(s["no"]), "title": " ".join(str(s["title"]).split()),
                              "page": s.get("printed_page")} for s in unit.get("sections", [])]}
        if not units:
            continue
        node = classes.setdefault(str(int(doc["class"])), {}).setdefault(subject, {"units": {}})
        for key, entry in units.items():
            node["units"].setdefault(key, {})[medium] = entry
    for subjects in classes.values():
        for node in subjects.values():
            node["units"] = dict(sorted(node["units"].items(),
                                        key=lambda kv: (kv[1][next(iter(kv[1]))]["term"] or 0,
                                                        kv[1][next(iter(kv[1]))]["no"])))
    return {"note": "Tables of contents only (titles and printed pages), keyed class -> subject -> unit "
                    "-> medium. Rebuilt by python -m app.book.ingest (or python -m app.book.booktree).",
            "classes": dict(sorted(classes.items(), key=lambda kv: int(kv[0])))}


def books_from(doc: dict) -> list[dict]:
    """The flat book list (one per book id) the lookups use, from either file layout."""
    if "books" in doc:  # the earlier layout: a list of books
        return [{**b, "subject": subject_of(b["book_id"], b.get("subject"))} for b in doc["books"]]
    books: dict[str, dict] = {}
    for klass, subjects in doc.get("classes", {}).items():
        for subject, node in subjects.items():
            for _key, by_medium in node.get("units", {}).items():
                for medium, unit in by_medium.items():
                    b = books.setdefault(unit["book_id"], {"book_id": unit["book_id"], "class": int(klass),
                                                           "term": unit.get("term"), "medium": medium,
                                                           "subject": subject, "units": []})
                    b["units"].append({"no": unit["no"], "title": unit["title"], "page": unit["page"],
                                       "sections": unit["sections"]})
    return list(books.values())


class BookTree:
    def __init__(self, data_dir: Path = DATA_DIR) -> None:
        self.data_dir = Path(data_dir)
        path = self.data_dir / TREE_FILE
        doc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"books": []}
        self.books: list[dict] = books_from(doc)
        self._chunks: dict[str, list[dict]] = {}
        self._lock = threading.Lock()

    def classes(self, subject: Optional[str] = None) -> list[int]:
        return sorted({b["class"] for b in self.books if subject is None or b["subject"] == subject})

    def subjects(self, klass: int) -> list[str]:
        """Subjects with a book for this class, in the usual order."""
        have = {b["subject"] for b in self.books if b["class"] == klass}
        return [s for s in SUBJECTS if s in have]

    def books_for(self, klass: int, medium: str = "en", subject: str = "science") -> list[dict]:
        """That class's books of the subject, in the asked medium when there is one."""
        found = [b for b in self.books if b["class"] == klass and b["subject"] == subject]
        return [b for b in found if b["medium"] == medium] or [b for b in found if b["medium"] == "en"] or found

    def units(self, klass: int, medium: str = "en", subject: str = "science") -> list[tuple[dict, dict]]:
        return sorted(((b, u) for b in self.books_for(klass, medium, subject) for u in b["units"]),
                      key=lambda pair: (pair[0].get("term") or 0, pair[1]["no"]))

    def unit(self, klass: int, no: int, medium: str = "en", subject: str = "science") -> Optional[tuple[dict, dict]]:
        return next(((b, u) for b, u in self.units(klass, medium, subject) if u["no"] == no), None)

    def english_title(self, klass: int, no: int, subject: str = "science") -> str:
        found = self.unit(klass, no, "en", subject)
        return found[1]["title"] if found else ""

    def subjects_text(self, klass: int) -> str:
        have = self.subjects(klass)
        names = [SUBJECT_NAMES[s] if s in have else f"{SUBJECT_NAMES[s]} (book coming soon)" for s in SUBJECTS]
        return f"Class {klass} subjects: " + ", ".join(names) + "."

    def map_text(self, klass: int, medium: str = "en", subject: str = "science") -> str:
        """The subjects line, then the units of the subject being discussed, for the system
        instruction (other subjects' units come on demand through list_units)."""
        pairs = self.units(klass, medium, subject)
        head = self.subjects_text(klass) if self.subjects(klass) else ""
        if not pairs:
            return head
        names = []
        for book, unit in pairs:
            title = unit["title"]
            if book["medium"] != "en":
                english = self.english_title(klass, unit["no"], subject)
                title = f"{title} ({english})" if english else title
            names.append(f"{unit['no']} {title}")
        term = pairs[0][0].get("term")
        scope = f" term {term}" if term else ""
        units = f"Class {klass} {SUBJECT_NAMES.get(subject, subject.title())}{scope}, {len(names)} units: " \
                + "; ".join(names) + "."
        return f"{units} {head}".strip()

    def book_chunks(self, book_id: str) -> list[dict]:
        """The locally parsed text of one book; empty on a clone without the parsed books."""
        with self._lock:
            if book_id not in self._chunks:
                path = self.data_dir / "book" / book_id / "chunks.json"
                try:
                    raw: Any = json.loads(path.read_text(encoding="utf-8"))
                    self._chunks[book_id] = raw if isinstance(raw, list) else raw.get("chunks", [])
                except (OSError, ValueError):
                    self._chunks[book_id] = []
            return self._chunks[book_id]


def _classes_from_books(books: list[dict]) -> dict:
    classes: dict[str, dict] = {}
    for b in books:
        node = classes.setdefault(str(b["class"]), {}).setdefault(b["subject"], {"units": {}})
        for u in b["units"]:
            node["units"].setdefault(unit_key(u["no"], b.get("term")), {})[b["medium"]] = {
                "no": u["no"], "term": b.get("term"), "book_id": b["book_id"], "title": u["title"],
                "page": u["page"], "sections": u["sections"]}
    return classes


def write(data_dir: Path = DATA_DIR) -> dict:
    """Rebuild from the parsed books here, keeping committed entries of books not parsed here."""
    tree = build(data_dir)
    if not tree["classes"]:
        return tree  # nothing parsed here: keep the committed file as it is
    path = Path(data_dir) / TREE_FILE
    try:
        old = books_from(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        old = []
    fresh = {b["book_id"] for b in books_from(tree)}
    merged = _classes_from_books([b for b in old if b["book_id"] not in fresh] + books_from(tree))
    for subjects in merged.values():
        for node in subjects.values():
            node["units"] = dict(sorted(node["units"].items(),
                                        key=lambda kv: (kv[1][next(iter(kv[1]))]["term"] or 0,
                                                        kv[1][next(iter(kv[1]))]["no"])))
    tree["classes"] = dict(sorted(merged.items(), key=lambda kv: int(kv[0])))
    with (Path(data_dir) / TREE_FILE).open("w", encoding="utf-8", newline=LF) as fh:
        fh.write(json.dumps(tree, ensure_ascii=False, indent=1) + LF)
    return tree


def main() -> None:
    tree = write()
    for b in books_from(tree):
        print(b["book_id"], "class", b["class"], b["subject"], b["medium"], len(b["units"]), "units")


if __name__ == "__main__":
    main()
