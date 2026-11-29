"""Book exercises: the end-of-unit questions with their printed numbering, parsed from the PDFs.

Packs list a unit's exercise questions without the book's numbering or MCQ options, so a student
saying "moonaavadhu paadam, rendaavadhu kelvi" could not be matched. This module re-reads the
exercise pages of each textbook PDF (parse only: no LLM, no network) into

    data/exercises/<book_id>.json
      {"book_id", "class", "medium", "term", "units": [{"unit_no", "parts": [
          {"part_no", "title", "kind", "options" (shared, assertion parts),
           "questions": [{"q_no", "text", "options", "page"}]}]}],
       "problems": [...]}          # what could not be parsed cleanly, never filled in

    python -E -P -m app.book.exercises            parse every PDF in data/source (offline)

and answers lookups with `find_exercise(settings, klass, medium, unit_no, part, q_no, page)`.
Run the parser with python -E -P (isolated from the environment and the current directory, as
for any parsing of downloaded files); the PDFs are only read.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Optional, Union

from rapidfuzz import fuzz

ROOT = Path(__file__).resolve().parent.parent.parent
LF = "\n"  # files are written with Unix line ends on every platform
EXERCISES_DIR = ROOT / "data" / "exercises"

ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6, "VII": 7, "VIII": 8, "IX": 9,
         "X": 10, "XI": 11, "XII": 12, "XIII": 13, "XIV": 14, "XV": 15}
_PART = re.compile(r"^(XV|XIV|XIII|XII|XI|X|IX|VIII|VII|VI|V|IV|III|II|I)\s*[.)]\s*(.*)$")
_Q = re.compile(r"^(\d{1,2})\s*[.)]\s*(.*)$")
_OPT = re.compile(r"^\(?([a-dA-D]|[அஆஇஈ])\s*[).]\s*(.*)$")
_OPT_SPLIT = re.compile(r"\s+(?=\(?(?:[b-dB-D]|[ஆஇஈ])\s*[).]\s)")
_START = re.compile(r"TEXT\s*BOOK\s+EXERCISES|\bEVALUATION\b|மதிப்பீடு|TEXTBOOK\s+EVALUATION", re.I)
_STOP = re.compile(r"REFERENCE\s+BOOKS?|INTERNET\s+RESOURCES|ICT\s+CORNER|CONCEPT\s+MAP|"
                   r"மேற்கோள்\s*நூல்|இணைய\s*வளங்கள்|இணையச்\s*செயல்பாடு|கருத்து\s*வரைபடம்", re.I)
_UNIT = re.compile(r"Unit[\s_\-]*(\d{1,2})", re.I)
# Maths books number their exercise sets inside a unit: "Exercise 2.3" (unit 2, set 3).
_MATH_EX = re.compile(r"^(?:EXERCISE|Exercise|பயிற்சி)\s*(\d{1,2})\s*\.\s*(\d{1,2})\b\.?\s*(.*)$")
_SECTION_HEAD = re.compile(r"^(\d{1,2})\.(\d{1,2})(?:\.\d{1,2})?\s+[A-Z஀-௿]")
_FOOTER = re.compile(r"\.indd|\d{1,2}/\d{1,2}/\d{4}|\d{1,2}:\d{2}:\d{2}\s*(AM|PM)?", re.I)
_PAGE_NO = re.compile(r"^\s*(\d{1,3})\s*$")
OPTION_INDEX = {"a": 0, "b": 1, "c": 2, "d": 3, "அ": 0, "ஆ": 1, "இ": 2, "ஈ": 3}

KINDS = [
    ("assertion", re.compile(r"assertion|consider the statement|கூற்று", re.I)),
    ("mcq", re.compile(r"choose|select|best answer|correct answer|தேர்ந்தெடு|தேர்வு செய்|சரியான\s*விடை|தேர்", re.I)),
    ("fill", re.compile(r"fill|blank|நிரப்பு|கோடிட்ட", re.I)),
    ("true_false", re.compile(r"true or false|true/false|சரியா|தவறா|சரி அல்லது தவறு", re.I)),
    ("match", re.compile(r"match|பொருத்து", re.I)),
]


_EXERCISE_WORDS = re.compile(r"answer|choose|fill|match|true|சரியான|விடை|பொருத்து|நிரப்பு", re.I)


def kind_of(title: str) -> str:
    for kind, pat in KINDS:
        if pat.search(title):
            return kind
    return "answer"


def _clean(text: str) -> str:
    from .extract import fix_tamil  # PyMuPDF is only needed when parsing

    text = text.replace("\xad", "").replace(" ", " ").replace(" ", " ").replace("\t", " ")
    return re.sub(r"\s+", " ", fix_tamil(text)).strip()


class _Parser:
    def __init__(self, book_id: str) -> None:
        self.book_id = book_id
        self.units: list[dict] = []
        self.problems: list[dict] = []
        self.unit_no: Optional[int] = None
        self.page: Optional[int] = None
        self.block: Optional[dict] = None
        self.part: Optional[dict] = None
        self.q: Optional[dict] = None
        self.opt: Optional[int] = None
        self.in_ex = False
        self.math = False  # inside an "Exercise u.n" set (maths numbering)

    def math_block(self, unit: int, set_no: int, rest: str) -> None:
        """'Exercise 2.3': a part numbered 3 of unit 2; its sums are the numbered questions."""
        self.unit_no = unit
        if self.block is None or self.block["unit_no"] != unit:
            self.block = next((u for u in self.units if u["unit_no"] == unit), None)
            if self.block is None:
                self.block = {"unit_no": unit, "parts": []}
                self.units.append(self.block)
        title = f"Exercise {unit}.{set_no}" + (f" {rest}" if rest else "")
        self.part = {"part_no": set_no, "title": title, "kind": "answer", "options": [], "questions": [],
                     "exercise": f"{unit}.{set_no}"}
        self.block["parts"].append(self.part)
        self.q, self.opt = None, None
        self.in_ex, self.math = True, True

    def problem(self, what: str, **kw: Any) -> None:
        self.problems.append({"what": what, "unit_no": self.unit_no, "page": self.page, **kw})

    def start_block(self) -> None:
        unit = self.unit_no
        if self.block is not None and not self.block["parts"] and self.block["unit_no"] == unit:
            return
        existing = next((u for u in self.units if u["unit_no"] == unit and unit is not None), None)
        if existing is not None and not existing["parts"]:
            self.block = existing
        else:
            self.block = {"unit_no": unit, "parts": []}
            self.units.append(self.block)
        self.part = self.q = None
        self.opt = None

    def line(self, raw: str) -> None:
        text = _clean(raw)
        if not text or _FOOTER.search(text):
            return
        mx = _MATH_EX.match(text)
        if mx:
            self.math_block(int(mx.group(1)), int(mx.group(2)), mx.group(3).strip())
            return
        if self.math and self.in_ex and _SECTION_HEAD.match(text):
            self.in_ex = False  # the next section of the unit: this exercise set is over
            return
        if _START.search(text):
            # The heading may come out of the PDF after the first part: it never cuts a block.
            if not self.in_ex:
                self.in_ex = True
                self.start_block()
            return
        m = _PART.match(text)
        if m and ROMAN[m.group(1)] == 1 and (self.in_ex or kind_of(m.group(2)) != "answer"
                                              or _EXERCISE_WORDS.search(m.group(2))):
            # "I. Choose the best answer." opens a unit's exercises even with no heading
            if not self.in_ex or self.block is None or self.block["parts"] or                     self.block["unit_no"] != self.unit_no:
                self.in_ex = True
                self.start_block()
        if not self.in_ex:
            return
        if _STOP.search(text):
            self.in_ex = False
            return
        if m and not self.math:
            no = ROMAN[m.group(1)]
            expected = len(self.block["parts"]) + 1 if self.block else 1
            if no == expected:
                self.part = {"part_no": no, "title": m.group(2).strip(), "kind": "answer",
                             "options": [], "questions": []}
                self.block["parts"].append(self.part)
                self.q, self.opt = None, None
                return
        if self.part is None:
            return
        m = _Q.match(text)
        if m:
            no = int(m.group(1))
            last = self.part["questions"][-1]["q_no"] if self.part["questions"] else 0
            if last < no <= last + 2:
                if no != last + 1:
                    self.problem("question number gap", part_no=self.part["part_no"], after=last, got=no)
                self.q = {"q_no": no, "text": m.group(2).strip(), "options": [], "page": self.page}
                self.part["questions"].append(self.q)
                self.opt = None
                return
        m = _OPT.match(text)
        if m and (self.q is not None or self.part["kind"] == "assertion"):
            pieces = _OPT_SPLIT.split(text)
            for piece in pieces:
                pm = _OPT.match(piece)
                if not pm:
                    self._continue(piece)
                    continue
                idx = OPTION_INDEX.get(pm.group(1).lower(), OPTION_INDEX.get(pm.group(1)))
                target = self.q["options"] if self.q is not None else self.part["options"]
                if idx == len(target):
                    target.append(pm.group(2).strip())
                    self.opt = idx
                else:
                    self._continue(piece)
            return
        self._continue(text)

    def _continue(self, text: str) -> None:
        if self.q is not None and self.opt is not None:
            self.q["options"][self.opt] = f"{self.q['options'][self.opt]} {text}".strip()
        elif self.q is not None:
            self.q["text"] = f"{self.q['text']} {text}".strip()
        elif self.part is not None and not self.part["questions"]:
            self.part["title"] = f"{self.part['title']} {text}".strip()
            self.part["kind"] = kind_of(self.part["title"])

    def finish(self) -> None:
        for u in self.units:
            u["parts"] = [p for p in u["parts"] if p["questions"] or p["kind"] == "match"]
            for p in u["parts"]:
                p["kind"] = kind_of(p["title"])
                with4 = sum(len(q["options"]) >= 3 for q in p["questions"])
                if p["kind"] not in ("mcq", "assertion") and p["questions"] and with4 >= 0.6 * len(p["questions"]):
                    p["kind"] = "mcq"  # the layout says so even when the heading text is garbled
                if p["kind"] == "assertion":
                    # options printed once after the statements belong to the whole part
                    for q in p["questions"]:
                        if len(q["options"]) == 4 and not p["options"]:
                            p["options"], q["options"] = q["options"], []
                if p["kind"] == "mcq":
                    for q in p["questions"]:
                        if len(q["options"]) != 4:
                            self.problems.append({"what": "mcq without 4 options", "unit_no": u["unit_no"],
                                                  "part_no": p["part_no"], "q_no": q["q_no"],
                                                  "options": len(q["options"]), "page": q["page"]})
                nos = [q["q_no"] for q in p["questions"]]
                if nos and nos != list(range(1, len(nos) + 1)):
                    self.problems.append({"what": "question numbers not consecutive", "unit_no": u["unit_no"],
                                          "part_no": p["part_no"], "q_nos": nos})
            if u["unit_no"] is None:
                self.problems.append({"what": "unit number not found", "parts": len(u["parts"])})
        self.units = [u for u in self.units if u["parts"]]


def parse_pdf(path: Path, book_id: str) -> dict:
    import fitz  # PyMuPDF

    from .limits import release

    parser = _Parser(book_id)
    doc = fitz.open(str(path))
    for index in range(len(doc)):
        release()
        try:
            text = doc.load_page(index).get_text()
        except Exception:  # a broken page (seen in one book): report it, keep going
            parser.problems.append({"what": "page could not be read", "page_index": index})
            continue
        lines = text.splitlines()
        footer = next((ln for ln in lines if ".indd" in ln), "")
        unit = _UNIT.search(footer)
        if unit:
            parser.unit_no = int(unit.group(1))
        first = next((ln for ln in lines if ln.strip()), "")
        number = _PAGE_NO.match(first)
        parser.page = int(number.group(1)) if number else None
        for i, ln in enumerate(lines):
            if i == 0 and number:
                continue
            parser.line(ln)
    parser.finish()
    return {"units": parser.units, "problems": parser.problems}


_ANSWERS = re.compile(r"^(answers?|விடை(\s?\S{0,6})?)$", re.I)  # "விடை டைகள்": an overprinted heading
_SUB_PART = re.compile(r"\((i{1,3}|iv|vi{0,3}|ix|x|xi{1,2})\)\s*")


def sub_parts(text: str) -> list[dict]:
    """'Find ... (i) 3 (ii) 4/7' -> [{"part": "i", "text": "3"}, {"part": "ii", "text": "4/7"}]."""
    bits = _SUB_PART.split(text)
    out = []
    for i in range(1, len(bits) - 1, 2):
        part, body = bits[i], bits[i + 1].strip()
        if body:
            out.append({"part": part, "text": body})
    numerals = [p["part"] for p in out]
    want = ["i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x", "xi", "xii"][:len(numerals)]
    return out if numerals == want and len(out) >= 2 else []


def parse_extracted(pages: list[dict], book_id: str) -> dict:
    """Maths exercises from the extracted pages (rows joined, so x^2, 6/7 read right), stopping
    at the answers at the end of the book. Each sum keeps its (i), (ii) parts."""
    from .subjects import reading_lines

    parser = _Parser(book_id)
    for page in pages:
        parser.page = page.get("printed")
        lines = reading_lines(page)
        if any(_ANSWERS.match(ln["text"].strip()) and ln["size"] >= 18 for ln in lines):
            break  # the answers pages repeat every "Exercise 2.3" heading
        for ln in lines:
            parser.line(ln["text"])
    parser.finish()
    for u in parser.units:
        for p in u["parts"]:
            for q in p["questions"]:
                q["parts"] = sub_parts(q["text"])
    return {"units": parser.units, "problems": parser.problems}


_FILE = re.compile(r"class(\d{2})_([a-z_]+?)_(EM|TM)(?:_term(\d))?\.pdf$", re.I)
_SUBJECT_CODES = {"science": "sci", "maths": "mat", "social": "soc", "english": "eng", "tamil": "tam"}
_FILE_SUBJECT = {"science": "science", "maths": "maths", "math": "maths", "mathematics": "maths",
                 "social": "social", "social_science": "social", "socialscience": "social",
                 "english": "english", "tamil": "tamil"}


def books_in(source: Path) -> list[dict]:
    """Every textbook PDF in the folder (MANIFEST ids where listed, else from the file name)."""
    listed = {}
    man = source / "MANIFEST.json"
    if man.exists():
        for b in json.loads(man.read_text(encoding="utf-8")).get("books", []):
            listed[b["filename"]] = b
    out = []
    for pdf in sorted(source.glob("*.pdf")):
        b = listed.get(pdf.name) or {}
        m = _FILE.match(pdf.name)
        if not m and not b:
            continue
        if m:
            klass, med, term = int(m.group(1)), "en" if m.group(3).upper() == "EM" else "ta", m.group(4)
            subject = _FILE_SUBJECT.get(m.group(2).lower(), m.group(2).lower())
        else:
            klass, med, term, subject = b["class"], b.get("medium", "en"), b.get("term"), "science"
        subject = b.get("subject") or subject
        code = _SUBJECT_CODES.get(subject, subject[:3])
        out.append({"id": b.get("id") or f"c{klass:02d}-{code}-{med}" + (f"-t{term}" if term else ""),
                    "filename": pdf.name, "class": int(b.get("class", klass)), "medium": b.get("medium", med),
                    "term": int(term) if term else None, "subject": subject})
    return out


def write_book(pdf: Path, book: dict, out: Path = EXERCISES_DIR, pages: Optional[list[dict]] = None) -> dict:
    """Parse one book's exercises into out/<book_id>.json; returns a one-line summary. A maths
    book is read from its extracted pages (pages, or data/book/<id>/extract.json) when given."""
    if pages is None and book.get("subject") == "maths":
        path = ROOT / "data" / "book" / book["id"] / "extract.json"
        if path.exists():
            pages = json.loads(path.read_text(encoding="utf-8"))["pages"]
    parsed = parse_extracted(pages, book["id"]) if pages is not None and book.get("subject") == "maths" \
        else parse_pdf(pdf, book["id"])
    doc = {"book_id": book["id"], "class": book["class"], "medium": book["medium"],
           "term": book.get("term"), "subject": book.get("subject", "science"), "source": Path(pdf).name,
           "note": "Exercise questions as printed in the textbook (parsed from the PDF, not edited). "
                   "problems lists what could not be parsed cleanly.", **parsed}
    out.mkdir(parents=True, exist_ok=True)
    with (out / f"{book['id']}.json").open("w", encoding="utf-8", newline=LF) as fh:
        fh.write(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))
    qs = sum(len(p["questions"]) for u in parsed["units"] for p in u["parts"])
    mcq = [q for u in parsed["units"] for p in u["parts"] if p["kind"] == "mcq" for q in p["questions"]]
    return {"book_id": book["id"], "subject": doc["subject"],
            "units": sorted({u["unit_no"] or 0 for u in parsed["units"]}),
            "questions": qs, "mcq": len(mcq), "mcq_4_options": sum(len(q["options"]) == 4 for q in mcq),
            "problems": len(parsed["problems"])}


def build_all(source: Path = ROOT / "data" / "source", out: Path = EXERCISES_DIR) -> list[dict]:
    report = []
    for book in books_in(source):
        try:
            report.append(write_book(source / book["filename"], book, out))
        except Exception as exc:
            report.append({"book_id": book["id"], "error": type(exc).__name__})
    return report


# ---- lookup ------------------------------------------------------------------------------------
_MEDIUM = {"english": "en", "en": "en", "tamil": "ta", "ta": "ta"}


def load_books(klass: int, medium: str, folder: Path = EXERCISES_DIR,
               subject: str = "science") -> list[dict]:
    code = _MEDIUM.get(str(medium).lower(), "en")
    books = []
    for f in sorted(folder.glob("*.json")):
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if doc.get("class") == klass and doc.get("medium") in (code, "both") and \
                doc.get("subject", "science") == subject:  # language books serve both media
            books.append(doc)
    return books


def _part_matches(part: dict, want: Union[int, str, None]) -> bool:
    if want is None:
        return True
    if isinstance(want, int) or (isinstance(want, str) and want.strip().isdigit()):
        return part["part_no"] == int(want)
    want = str(want).strip().lower()
    if want in {k for k, _ in KINDS} | {"answer"}:
        return part["kind"] == want
    return fuzz.partial_ratio(want, part["title"].lower()) >= 80


def _entry(book: dict, unit: dict, part: dict, q: dict) -> dict:
    out = {"book_id": book["book_id"], "class": book["class"], "term": book.get("term"),
           "unit_no": unit["unit_no"], "part_no": part["part_no"], "part_title": part["title"],
           "kind": part["kind"], "q_no": q["q_no"], "question": q["text"],
           "options": q["options"] or part.get("options", []), "page": q["page"]}
    if part.get("exercise"):
        out["exercise"] = part["exercise"]  # maths: "Exercise 2.3"
    if q.get("parts"):
        out["parts"] = q["parts"]  # the sum's (i), (ii), ... parts
    return out


_LABEL = re.compile(r"^\D*?(\d{1,2})\s*[.\-]\s*(\d{1,2})\s*$")


def exercise_label(label: Union[str, int, float, None]) -> Optional[tuple[int, int]]:
    """'2.3', 'Exercise 2.3', 'ex 2-3' -> (2, 3); anything else -> None."""
    if label is None:
        return None
    m = _LABEL.match(str(label).strip())
    return (int(m.group(1)), int(m.group(2))) if m else None


def find_exercise(settings: Any, klass: int, medium: str, unit_no: Optional[int] = None,
                  part: Union[int, str, None] = None, q_no: Optional[int] = None,
                  page: Optional[int] = None, subject: str = "science",
                  exercise: Union[str, None] = None) -> dict:
    """Look up a book exercise by the numbers a student says. exercise = a maths set label
    ("2.3": unit 2, Exercise 2.3), used with q_no for "exercise 2.3, 5th sum". JSON-friendly result:

        {"found": True, "match": {unit_no, part_no, part_title, kind, q_no, question, options, page}}
        {"found": False, "ambiguous": True, "clarify": "...", "candidates": [...]}   several fit
        {"found": False, "nearest": [...], "reason": "..."}                          nothing fits

    The nearest questions are offered instead of "I don't know" when a number does not exist.
    """
    folder = Path(getattr(settings, "data_dir", ROOT / "data")) / "exercises" if settings is not None else EXERCISES_DIR
    if not folder.exists():
        folder = EXERCISES_DIR
    books = load_books(int(klass), medium, folder, subject) or load_books(int(klass), "en", folder, subject)
    if not books:
        return {"found": False, "reason": f"no exercises for class {klass}", "nearest": []}
    every = [(b, u, p, q) for b in books for u in b["units"] for p in u["parts"] for q in p["questions"]]
    label = exercise_label(exercise)
    if label is not None:
        unit_no, part = label[0], None
        chosen = [x for x in every if x[2].get("exercise") == f"{label[0]}.{label[1]}"]
        if not chosen:
            near = [x for x in every if x[1]["unit_no"] == label[0] and x[2].get("exercise")] or \
                [x for x in every if x[2].get("exercise")]
            return {"found": False, "reason": f"no Exercise {label[0]}.{label[1]} in this book",
                    "exercises": sorted({x[2]["exercise"] for x in near},
                                        key=lambda e: [int(n) for n in e.split(".")])[:12],
                    "nearest": [_entry(*x) for x in near[:3]]}
        every = chosen

    def fits(b, u, p, q, *, use_q=True, use_part=True, use_unit=True, use_page=True) -> bool:
        return ((not use_unit or unit_no is None or u["unit_no"] == int(unit_no)) and
                (not use_part or _part_matches(p, part)) and
                (not use_q or q_no is None or q["q_no"] == int(q_no)) and
                (not use_page or page is None or q["page"] == int(page)))

    hits = [x for x in every if fits(*x)]
    if len(hits) == 1:
        match = _entry(*hits[0])
        data_dir = Path(getattr(settings, "data_dir", ROOT / "data")) if settings is not None else ROOT / "data"
        return {"found": True, "match": match, "grounding": grounding(data_dir, match),
                "teach_back_offer_s": 10}
    if len(hits) > 1:
        units = sorted({h[1]["unit_no"] for h in hits if h[1]["unit_no"] is not None})
        parts = sorted({(h[2]["part_no"], h[2]["title"]) for h in hits})
        if unit_no is None and len(units) > 1:
            clarify = f"Which lesson (unit)? It is there in units {', '.join(map(str, units[:6]))}."
        elif len(parts) > 1:
            clarify = "Which part? " + "; ".join(f"{n}. {t}" for n, t in parts[:4])
        else:
            clarify = "Which question number?"
        return {"found": False, "ambiguous": True, "clarify": clarify,
                "candidates": [_entry(*h) for h in hits[:5]]}
    # Nothing fits: relax the question number, then the part, then the page, and offer the nearest.
    for relax in ({"use_q": False}, {"use_q": False, "use_part": False},
                  {"use_q": False, "use_page": False}, {"use_q": False, "use_part": False, "use_page": False}):
        near = [x for x in every if fits(*x, **relax)]
        if near:
            if q_no is not None:
                near.sort(key=lambda x: abs(x[3]["q_no"] - int(q_no)))
            return {"found": False, "reason": "no question with those numbers",
                    "nearest": [_entry(*x) for x in near[:3]]}
    return {"found": False, "reason": "no question with those numbers",
            "nearest": [_entry(*x) for x in every[:3]]}


def main(argv: Optional[list[str]] = None) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    for row in build_all():
        print(json.dumps(row, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


def annotate_packs(packs_dir: Path = ROOT / "data" / "packs", folder: Path = EXERCISES_DIR,
                   write: bool = False) -> dict:
    """Add the printed numbering to the packs' exercise_questions (unit_no, part_no, q_no,
    options), matching each question's text to the parsed book (rapidfuzz ratio >= 90).
    Only those four fields change; questions that do not match are left as they are."""
    index: dict[tuple, list[dict]] = {}
    for f in folder.glob("*.json"):
        doc = json.loads(f.read_text(encoding="utf-8"))
        for u in doc["units"]:
            for p in u["parts"]:
                for q in p["questions"]:
                    index.setdefault((doc["class"], doc["medium"]), []).append(
                        {"unit_no": u["unit_no"], "part_no": p["part_no"], "q_no": q["q_no"],
                         "options": q["options"] or p.get("options", []), "text": q["text"]})
    stats = {"packs": 0, "questions": 0, "matched": 0, "changed_packs": 0}
    for f in sorted(packs_dir.glob("*.json")):
        pack = json.loads(f.read_text(encoding="utf-8"))
        qs = pack.get("exercise_questions") or []
        if not qs:
            continue
        stats["packs"] += 1
        pool = index.get((pack.get("class"), pack.get("medium", "en")), [])
        changed = False
        for q in qs:
            stats["questions"] += 1
            text = re.sub(r"\s+", " ", str(q.get("text", ""))).strip().lower()
            best, score = None, 0.0
            for cand in pool:
                s = fuzz.ratio(text, cand["text"].lower())
                if s > score:
                    best, score = cand, s
            if best is None or score < 90:
                continue
            stats["matched"] += 1
            new = {"unit_no": best["unit_no"], "part_no": best["part_no"], "q_no": best["q_no"],
                   "options": best["options"]}
            if any(q.get(k) != v for k, v in new.items()):
                q.update(new)
                changed = True
        if changed:
            stats["changed_packs"] += 1
            if write:
                with f.open("w", encoding="utf-8", newline=LF) as fh:
                    fh.write(json.dumps(pack, ensure_ascii=False, indent=1))
    return stats


def grounding(data_dir: Path, match: dict, limit: int = 2) -> list[dict]:
    """The pack sections that answer this exercise (packs list their exercise questions), with
    their key ideas and book quotes, so an answer can be grounded in the pack and the book."""
    out = []
    for f in sorted((Path(data_dir) / "packs").glob("*.json")):
        try:
            pack = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if pack.get("class") != match.get("class"):
            continue
        for q in pack.get("exercise_questions") or []:
            if (q.get("unit_no"), q.get("part_no"), q.get("q_no")) == \
                    (match.get("unit_no"), match.get("part_no"), match.get("q_no")):
                out.append({"topic_id": pack["id"], "title_en": pack.get("title_en"),
                            "page": pack.get("page"),
                            "ideas": [{"en": i.get("en"), "evidence": i.get("evidence"), "page": i.get("page")}
                                      for i in pack.get("key_ideas") or []]})
                break
        if len(out) >= limit:
            break
    return out


# ---- listing (GET /api/exercises) --------------------------------------------------------------
def _units(books: list[dict]) -> dict[int, list[dict]]:
    """Parts per unit number, blocks of the same unit merged in book order."""
    out: dict[int, list[dict]] = {}
    for b in books:
        for u in b["units"]:
            if u["unit_no"] is None:
                continue
            out.setdefault(int(u["unit_no"]), []).extend(u["parts"])
    return dict(sorted(out.items()))


def list_units(books: list[dict]) -> list[dict]:
    rows = []
    for no, parts in _units(books).items():
        pages = sorted({q["page"] for p in parts for q in p["questions"] if q.get("page")})
        rows.append({"unit_no": no, "parts": len(parts),
                     "questions": sum(len(p["questions"]) for p in parts), "pages": pages})
    return rows


def _tidy(text: str) -> str:
    """Printed titles sometimes carry a stray control character from the PDF (a bell)."""
    return re.sub(r"[\x00-\x1f\x7f]", "", str(text or "")).strip()


def unit_parts(books: list[dict], unit_no: int) -> Optional[list[dict]]:
    parts = _units(books).get(int(unit_no))
    if parts is None:
        return None
    return [{"part_no": p["part_no"], "title": _tidy(p["title"]), "kind": p["kind"],
             "questions": len(p["questions"])} for p in parts]


def part_questions(books: list[dict], unit_no: int, part: Union[int, str]) -> Optional[dict]:
    parts = _units(books).get(int(unit_no)) or []
    found = next((p for p in parts if _part_matches(p, part)), None)
    if found is None:
        return None
    return {"part_no": found["part_no"], "title": _tidy(found["title"]), "kind": found["kind"],
            "options": found.get("options", []),
            "questions": [{"q_no": q["q_no"], "question": q["text"], "options": q["options"],
                           "page": q["page"]} for q in found["questions"]]}
