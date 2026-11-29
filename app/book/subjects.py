"""Units and sections for the Maths, Social Science, English and Tamil books.

The science builder (structure.py) learns one heading font per book and finds units by a "Unit"
line. The other books open their units differently, so this module first finds every unit and
part opener page, then reads the pages in between:

  maths    a big chapter number (40-62 pt) and the chapter title on the opener page; sections are
           numbered headings "1.3 Representation of a Set" (subsections "1.3.2 ..."); "Example",
           "Activity", "Thinking Corner", "Note" and "Exercise 1.1" blocks stay in the unit text.
  social   HISTORY / GEOGRAPHY / CIVICS / ECONOMICS divider pages (units are numbered again in
           each part, so the book's units are numbered 1..N and titled "History 2: ..."); unit
           openers carry "Unit - 3", "UNIT 3", "அலகு - 1" or a big number; numbered (or, where the
           book has none, bold) section headings.
  english  part openers (Prose, Poem, Supplementary, Drama) with "Unit N" or a big unit number
           and the part title; every part is a section, and so is each "Grammar" lesson.
  tamil    இயல் openers: the theme page (with கற்றல் நோக்கங்கள்) names the unit; each part
           opener (கவிதைப் பேழை, உரைநடை உலகம், விரிவானம், கற்கண்டு, ...) is a section.

Lines of one printed row are joined left to right, stacked fractions as "a/b", so maths text
reads in order ("Find two numbers between 6/7 and 12/13"). Output has the shape structure.py
writes: units -> sections with id, no, title, printed_page, blocks.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Optional

from .structure import (ACTIVITY_RE, FACT_RE, SKIP_RE, TAMIL, _box_kind, _clean_lines, _col, _inside,
                        _join, _table_text, _title_case)

CODES = {"maths": "mat", "social": "soc", "english": "eng", "tamil": "tam", "science": ""}

NUMBERED = re.compile(r"^(\d{1,2})\s*\.\s*(\d{1,2})(?:\s*\.\s*(\d{1,2}))?\s*\.?\s*(.*)$")
EXAMPLE_RE = re.compile(r"^(example|illustration|எடுத்துக்காட்டு)\b", re.I)
SOLUTION_RE = re.compile(r"^(solution|proof|தீர்வு|நிரூபணம்)\b", re.I)
MORE_ACTIVITY = re.compile(r"^(thinking corner|think|try these|try this|activity|project|"
                           r"சிந்தனைக்\s*களம்|சிந்திக்க|முயன்று\s*பார்|செயல்பாடு|இவற்றை\s*முயல்க)", re.I)
NOTE_RE = re.compile(r"^(note|remember|info bits|do you know|did you know|"
                     r"குறிப்பு|நினைவில்|தெரியுமா|உங்களுக்குத்\s*தெரியுமா)", re.I)
EXERCISE_RE = re.compile(r"^(exercise|பயிற்சி)\s*\d{1,2}\s*\.\s*\d{1,2}\b|"
                         r"^(exercises?|evaluation|textbook exercises?|unit exercise|"
                         r"மதிப்பீடு|திறன்\s*அறிவோம்|கற்பவை\s*கற்றபின்|பாடநூல் வினாக்கள்)\s*\.*\s*$", re.I)
LEARNING_RE = re.compile(r"^(learning (objectives|outcomes)|கற்றல்\s*(நோ|விளை))", re.I)
END_MATTER = re.compile(r"^(answers?|glossary|notes?|list of authors|textbook development|"
                        r"time\s*line|விடை|கலைச்சொற்கள்|சொல்லடைவு|பாடநூல் உருவாக்க)", re.I)
NOT_TITLE = re.compile(r"^(contents?|table of contents|preface|index|learning (objectives|outcomes)|"
                       r"ict corner|e-?book|assessment|பொருளடக்கம்|முகவுரை|கற்றல்)\b|"
                       r"^(introduction|unit|chapter|lesson|அறிமுகம்|இயல்|அலகு|பாடம்)\s*[-–]?\s*\d*\s*$", re.I)

SOCIAL_PARTS = [("History", "வரலாறு", r"^history$|^வரல\S{0,2}று$"),
                ("Geography", "புவியியல்", r"^geography$|^புவியியல்$"),
                ("Civics", "குடிமையியல்", r"^civics$|^குடி\S{0,4}யியல்$"),
                ("Economics", "பொருளியல்", r"^economics$|^\S{0,4}ருளியல்$")]
ENGLISH_PARTS = {"prose": "Prose", "poem": "Poem", "supplementary": "Supplementary",
                 "supplementary reader": "Supplementary", "drama": "Drama", "play": "Play"}
TAMIL_PARTS = [("poem", r"கவிதைப்\s*பேழை|செய்யுள்"), ("prose", r"உரைநடை"),
               ("supplementary", r"விரிவானம்|துணைப்பாடம்"), ("grammar", r"கற்கண்டு|இலக்கணம்"),
               ("thirukkural", r"திருக்குறள்")]
TAMIL_NUMBERS = {"ஒன்று": 1, "இரண்டு": 2, "மூன்று": 3, "நான்கு": 4, "ஐந்து": 5, "ஆறு": 6,
                 "ஏழு": 7, "எட்டு": 8, "ஒன்பது": 9, "பத்து": 10}
_VIRAMA = "்"


def _norm(text: str) -> str:
    """Text for matching labels: no spaces, punctuation or stray virama (அ்லகு -> அலகு)."""
    text = re.sub(r"(?<=[\u0b85-\u0b94])\u0bcd", "", text.replace(_VIRAMA + _VIRAMA, _VIRAMA))
    return re.sub(r"[\s\-–—:.,*()\ufffd]+", "", text).lower()


def _tamil_key(text: str) -> str:
    return re.sub(rf"[{_VIRAMA}\s\-–.:,]", "", text)


def tamil_number(text: str) -> Optional[int]:
    key = _tamil_key(text)
    for word, n in TAMIL_NUMBERS.items():
        if key == _tamil_key(word):
            return n
    return None


# ---- rows: pieces of one printed line, joined left to right --------------------------------

def _overlap(a: list, b: list) -> float:
    lo, hi = max(a[1], b[1]), min(a[3], b[3])
    h = min(a[3] - a[1], b[3] - b[1]) or 1.0
    return max(0.0, hi - lo) / h


def _glue(left: str, right: str, gap: float) -> str:
    if not left:
        return right
    if right[:1] and ("ா" <= right[0] <= "ௗ" or right[0] == _VIRAMA):
        return left + right  # a Tamil vowel sign split off its letter by the legacy font
    if gap < 1.2 and TAMIL.search(left[-1:] + right[:1]):
        return left + right
    return f"{left} {right}"


def two_columns(lines: list[dict], width: float) -> bool:
    """A page set in two columns: few long lines cross the middle."""
    mid = width / 2
    long = [ln for ln in lines if len(ln["text"]) >= 25]
    if len(long) < 4:
        return False
    across = sum(1 for ln in long if _col(ln["bbox"], mid) == -1)
    return across < 0.25 * len(long)


def merge_rows(lines: list[dict], width: float) -> list[dict]:
    """Join the pieces of one printed row (same column, vertically overlapping, close together).
    Two short pieces stacked in one row are a fraction: "6" over "7" -> "6/7"."""
    mid = width / 2
    two = two_columns(lines, width)
    rows: list[list[dict]] = []
    for ln in sorted(lines, key=lambda l: (l["bbox"][1], l["bbox"][0])):
        col = _col(ln["bbox"], mid) if two else 0
        for row in reversed(rows[-6:]):
            # the row's longest piece is its line of text: rows never grow into the next line
            anchor = max(row, key=lambda x: len(x["text"].strip()))
            ac = (anchor["bbox"][1] + anchor["bbox"][3]) / 2
            lc = (ln["bbox"][1] + ln["bbox"][3]) / 2
            near = _overlap(ln["bbox"], anchor["bbox"]) >= 0.5 or (
                len(ln["text"].strip()) <= 15 and abs(lc - ac) <= 0.75 * anchor["size"])
            if anchor["_col"] == col and col != -1 and near \
                    and (abs(ln["size"] - anchor["size"]) <= 4 or 0.45 <= ln["size"] / anchor["size"] <= 2.2):
                row.append({**ln, "_col": col})
                break
        else:
            rows.append([{**ln, "_col": col}])
    out = []
    for row in rows:
        if len(row) == 1:
            out.append({k: v for k, v in row[0].items() if k != "_col"})
            continue
        row.sort(key=lambda l: l["bbox"][0])
        big = max(l["size"] for l in row)
        base = [l for l in row if l["size"] >= 0.8 * big]
        cy = sum((l["bbox"][1] + l["bbox"][3]) / 2 for l in base) / len(base)
        level = [abs((l["bbox"][1] + l["bbox"][3]) / 2 - cy) < 0.2 * big for l in row]
        pieces: list[dict] = []
        for ln in row:  # stacked pieces (numerator over denominator)
            prev = pieces[-1] if pieces else None
            if prev is not None and len(prev["text"]) <= 15 and len(ln["text"]) <= 15:
                lo, hi = max(prev["bbox"][0], ln["bbox"][0]), min(prev["bbox"][2], ln["bbox"][2])
                narrow = min(prev["bbox"][2] - prev["bbox"][0], ln["bbox"][2] - ln["bbox"][0]) or 1.0
                pc, lc = (prev["bbox"][1] + prev["bbox"][3]) / 2, (ln["bbox"][1] + ln["bbox"][3]) / 2
                if hi - lo >= 0.5 * narrow and abs(prev["bbox"][1] - ln["bbox"][1]) >= 0.5 * ln["size"] \
                        and min(pc, lc) < cy - 0.2 * big and max(pc, lc) > cy + 0.2 * big and any(level):
                    top, bot = (prev, ln) if prev["bbox"][1] < ln["bbox"][1] else (ln, prev)
                    t, b = top["text"].strip(), bot["text"].strip()
                    t = f"({t})" if " " in t else t
                    b = f"({b})" if " " in b else b
                    pieces[-1] = {**prev, "text": f"{t}/{b}",
                                  "bbox": [min(prev["bbox"][0], ln["bbox"][0]), min(prev["bbox"][1], ln["bbox"][1]),
                                           max(prev["bbox"][2], ln["bbox"][2]), max(prev["bbox"][3], ln["bbox"][3])]}
                    continue
            if prev is not None and ln["bbox"][0] - prev["bbox"][2] > max(3.0 * ln["size"], 40):
                pieces.append({**ln, "_break": True})  # far apart: separate cells, keep a gap
                continue
            pieces.append(ln)
        main = max(row, key=lambda l: len(l["text"]))
        text, last = "", None
        for p in pieces:
            gap = p["bbox"][0] - last["bbox"][2] if last is not None else 0
            piece = p["text"].strip()
            if p["size"] < 0.8 * big and text and "/" not in piece:  # an exponent or an index
                pc = (p["bbox"][1] + p["bbox"][3]) / 2
                mark = "^" if pc < cy - 0.1 * big else "_" if pc > cy + 0.1 * big else ""
                if mark and gap < 0.6 * big:
                    text = text.rstrip() + mark + piece
                    last = p
                    continue
            text = _glue(text, piece, gap) if not p.get("_break") else f"{text}   {piece}"
            last = p
        if len(row) >= 5 and sum(len(l["text"].strip()) for l in row) <= 3 * len(row):
            # an equation set glyph by glyph: "( 3 x + 5 y )" -> "(3x + 5y)"
            text = re.sub(r"(?<=\d) (?=[a-zA-Z](?![a-zA-Z]))", "", text)
            text = re.sub(r"\( ", "(", re.sub(r" \)", ")", text))
        out.append({"text": re.sub(r"\s+", " ", text).strip(), "size": main["size"], "bold": main["bold"],
                    "font": main["font"],
                    "bbox": [min(l["bbox"][0] for l in row), min(l["bbox"][1] for l in row),
                             max(l["bbox"][2] for l in row), max(l["bbox"][3] for l in row)]})
    return out


def page_items(page: dict) -> list[dict]:
    """Lines (rows merged), boxes and tables of a page in reading order (bands x columns x y)."""
    mid = page["width"] / 2
    lines = merge_rows(_clean_lines(page), page["width"])
    items: list[dict] = []
    used: set[int] = set()
    for t in page.get("tables", []):
        members = [i for i, ln in enumerate(lines) if _inside(ln["bbox"], t["bbox"])]
        if len(members) < 2:
            continue
        used.update(members)
        items.append({"kind": "table", "bbox": t["bbox"], "rows": t["rows"]})
    for r in sorted(page.get("boxes", []), key=lambda r: (r[2] - r[0]) * (r[3] - r[1])):
        members = [i for i, ln in enumerate(lines) if i not in used and _inside(ln["bbox"], r)]
        if not members:
            continue
        used.update(members)
        items.append({"kind": "box", "bbox": r, "lines": [lines[i] for i in members]})
    for i, ln in enumerate(lines):
        if i in used:
            continue
        in_img = any(_inside(ln["bbox"], im, pad=0) for im in page.get("images", []))
        items.append({"kind": "figure" if in_img else "line", "bbox": ln["bbox"], "line": ln})
    two = two_columns(lines, page["width"])
    for it in items:
        it["col"] = _col(it["bbox"], mid) if two else 0
    cuts = sorted(it["bbox"][1] for it in items if it["col"] == -1)

    def key(it):
        y = it["bbox"][1]
        band = sum(1 for c in cuts if c <= y)
        return (band, 0 if it["col"] == -1 else 1 + it["col"], y, it["bbox"][0])

    return sorted(items, key=key)


def reading_lines(page: dict) -> list[dict]:
    """Every line of a page (rows merged) in reading order, tables and boxes included."""
    plain = {**page, "tables": [], "boxes": [], "images": []}
    return [it["line"] for it in page_items(plain)]


# ---- openers ---------------------------------------------------------------------------------

def body_size(pages: list[dict]) -> float:
    c: Counter = Counter()
    for p in pages:
        for ln in p["lines"]:
            if ln["size"] >= 8:
                c[ln["size"]] += len(ln["text"])
    return c.most_common(1)[0][0] if c else 12.0


def _top_lines(page: dict, frac: float = 0.42) -> list[dict]:
    H = page["height"]
    seen, out = set(), []
    for ln in _clean_lines(page):
        if ln["bbox"][1] > H * frac:
            continue
        key = (ln["text"], round(ln["bbox"][1]))
        if key in seen:  # overprinted ("fake bold") titles come twice
            continue
        seen.add(key)
        out.append(ln)
    return out


def _title_from(lines: list[dict], min_size: float, exclude) -> tuple[str, list[dict]]:
    cands = [ln for ln in lines if ln["size"] >= min_size and len(ln["text"].strip()) >= 2
             and not exclude(ln) and not NOT_TITLE.match(ln["text"].strip())
             and not re.fullmatch(r"[\d\s.\-–]+", ln["text"]) and not END_MATTER.match(ln["text"].strip())
             and not EXERCISE_RE.match(ln["text"].strip())
             and len(re.sub(r"[^\w]", "", ln["text"])) > 3
             and _tamil_key(ln["text"]) not in ("அலகு", "அைகு", "பாடம", "ாடம", "பாடடம")]
    if not cands:
        return "", []
    upright = [ln for ln in cands if "italic" not in ln["font"].lower()]
    cands = upright or cands  # the author's name under a title is set in italics
    top = max(cands, key=lambda l: l["size"])
    group = sorted([ln for ln in cands if abs(ln["size"] - top["size"]) <= 0.8], key=lambda l: (l["bbox"][1], l["bbox"][0]))
    # keep the block of lines that touches the biggest line (a title wrapped on 2-4 lines)
    block, last = [], None
    for ln in group:
        if last is None or ln["bbox"][1] - last["bbox"][3] <= 1.6 * ln["size"]:
            block.append(ln)
        elif top in block:
            break
        else:
            block = [ln]
        last = ln
    if top not in block:
        block = [top]
    kept: list[str] = []  # overprinted titles come in pieces: "பெரியபுரா", "பெரியபுராணம்", "ணம்"
    for t in sorted({ln["text"].strip() for ln in block}, key=len, reverse=True):
        c = t.replace(" ", "")
        if not any(c in k.replace(" ", "") for k in kept):
            kept.append(t)
    order = {ln["text"].strip(): (ln["bbox"][1], ln["bbox"][0]) for ln in block}
    text = " ".join(sorted(kept, key=lambda t: order[t]))
    return re.sub(r"\s+", " ", text).strip(" *-–:"), block


def _lone_number(ln: dict, min_size: float) -> Optional[int]:
    t = ln["text"].strip()
    if ln["size"] >= min_size and re.fullmatch(r"\d{1,2}", t) and 0 < int(t) <= 40:
        return int(t)
    return None


_MARKER = re.compile(r"^(unit|chapter|lesson|அலகு|அல|பாடம்|இயல்)(\d{1,2}|[ivx]{1,4})?$")  # அல: a cut glyph
_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10}


def _marker(ln: dict) -> tuple[Optional[str], Optional[int]]:
    m = _MARKER.match(_norm(ln["text"]))
    if not m:
        return None, None
    n = m.group(2)
    return m.group(1), (int(n) if n.isdigit() else _ROMAN.get(n)) if n else None


def find_openers(pages: list[dict], subject: str, body: float, medium: str = "en") -> list[dict]:
    """Every unit / part opener page: {"index", "kind": unit|part|theme|divider|end, ...}."""
    out = []
    for p in pages:
        top = _top_lines(p)
        allp = _clean_lines(p)
        rec: Optional[dict] = None
        if any(re.match(r"^(table of contents|contents?|பொருளடக்கம்|பாடப்\s*பொருளடக்கம்)\b", ln["text"].strip(), re.I)
               or re.search(r"பொ\S{0,3}ருளடக்கம்", ln["text"]) for ln in top):
            out.append({"kind": "contents", "index": p["index"]})
            continue
        if subject in ("maths", "social", "science"):
            if subject == "social":
                for en, ta, pat in SOCIAL_PARTS:
                    big = [ln for ln in allp if ln["size"] >= 26 and re.match(pat, _norm(ln["text"]))]
                    if big and len(allp) <= 14:
                        rec = {"kind": "divider", "part": ta if medium == "ta" else en}
                        break
            if rec is None:
                markers = [(ln, *_marker(ln)) for ln in top if ln["size"] >= 14]
                markers = [m for m in markers if m[1] in ("unit", "chapter", "lesson", "அலகு", "அல", "பாடம்")]
                nums = [(ln, _lone_number(ln, 40 if subject == "maths" else 30)) for ln in top]
                nums = [(ln, n) for ln, n in nums if n]
                if subject == "maths" and nums or subject in ("social", "science") and (markers or nums):
                    no = next((m[2] for m in markers if m[2]), None) or (nums[0][1] if nums else None)
                    if no is None:  # "Unit" and the number on the next line
                        nxt = [_lone_number(ln, 14) for ln in top]
                        no = next((n for n in nxt if n), None)
                    skip = {id(m[0]) for m in markers} | {id(ln) for ln, _ in nums}
                    title, used = _title_from(top, max(body + 3.5, 15.5), lambda l: id(l) in skip
                                              or _lone_number(l, 14) is not None)
                    if no is not None:
                        rec = {"kind": "unit", "no": no, "title": title}
        elif subject == "english":
            markers = [(ln, *_marker(ln)) for ln in top if ln["size"] >= 14]
            markers = [m for m in markers if m[1] == "unit"]
            nums = [(ln, _lone_number(ln, 30)) for ln in top]
            nums = [(ln, n) for ln, n in nums if n]
            label = next((ENGLISH_PARTS[_norm(ln["text"]).replace("reader", " reader").strip()]
                          for ln in top if ln["size"] >= 13 and
                          _norm(ln["text"]).replace("reader", " reader").strip() in ENGLISH_PARTS), None)
            skip = {id(m[0]) for m in markers} | {id(ln) for ln, _ in nums}
            if len({n for _ln, n in nums}) > 1:
                nums = []  # a page of big numbers (how to use the book, contents)
            title, _used = _title_from(top, max(body + 3.5, 15.5), lambda l: id(l) in skip or (
                _norm(l["text"]).replace("reader", " reader").strip() in ENGLISH_PARTS) or
                _lone_number(l, 14) is not None or re.match(r"^section\s*-?\s*[ivx]+$", l["text"].strip(), re.I)
                or re.match(r"^grammar\b", l["text"].strip(), re.I))
            no = next((m[2] for m in markers if m[2]), None) or (nums[0][1] if nums else None)
            if re.match(r"^(english|how to|texts? for listening|listening passage|acknowledg)", title or "", re.I):
                title = ""
            if (markers or nums or label) and title:
                rec = {"kind": "part", "no": no, "title": title, "label": label}
            elif markers and no and not title and len(allp) <= 8:
                rec = {"kind": "unit-page", "no": no}  # "Unit - 1" alone on a page
        elif subject == "tamil":
            marks = [ln for ln in top if ln["size"] >= 14 and _marker(ln)[0] == "இயல்"]
            words = [(ln, tamil_number(ln["text"])) for ln in top if ln["size"] >= 16]
            words = [(ln, n) for ln, n in words if n]
            digits = [(ln, _lone_number(ln, 16)) for ln in top]
            digits = [(ln, n) for ln, n in digits if n] if marks else []
            no = (words or digits or [(None, None)])[0][1]
            if no is not None:
                skip = {id(ln) for ln in marks} | {id(ln) for ln, _ in words + digits}
                title, _used = _title_from(_top_lines(p, 0.3), 19, lambda l: id(l) in skip or
                                           tamil_number(l["text"]) is not None or _marker(l)[0] is not None)
                label = None
                for kind, pat in TAMIL_PARTS:
                    hit = next((ln for ln in top if 12.5 <= ln["size"] <= 18 and re.search(pat, ln["text"])
                                and len(ln["text"]) <= 24), None)
                    if hit:
                        label = (kind, hit["text"].strip())
                        break
                if title:
                    theme = any(ln["text"].strip().startswith("கற்றல்") for ln in allp)
                    rec = {"kind": "theme" if theme else "part", "no": no, "title": title, "label": label}
        if rec is None:
            first = [ln for ln in top if ln["size"] >= max(body + 6, 19)]
            if first and END_MATTER.match(_norm(first[0]["text"]) if TAMIL.search(first[0]["text"])
                                          else first[0]["text"].strip()):
                rec = {"kind": "end"}
        if rec is not None:
            rec["index"] = p["index"]
            out.append(rec)
    return out


# ---- builder ---------------------------------------------------------------------------------

class SubjectBuilder:
    def __init__(self, extracted: dict, *, klass: int, term: Optional[int], medium: str, book_id: str,
                 subject: str):
        self.pages = extracted["pages"]
        self.klass, self.term, self.medium, self.book_id, self.subject = klass, term, medium, book_id, subject
        # science keeps its old ids ("c9-3.2"); the others carry the subject ("c9-mat-3.2")
        self.prefix = f"c{klass}" + (f"-{CODES[subject]}" if CODES[subject] else "") + (f"-t{term}" if term else "")
        self.body = body_size(self.pages)
        self.units: list[dict] = []
        self.unit: Optional[dict] = None
        self.section: Optional[dict] = None
        self.block: Optional[dict] = None
        self.mode = "front"  # front | body | skip | end
        self.part_name: Optional[str] = None
        self.printed_unit: Optional[int] = None
        self.style = self._section_style()

    # ---- learned style ---------------------------------------------------------------------
    def _section_style(self) -> dict:
        nums: Counter = Counter()
        subs: Counter = Counter()
        for p in self.pages:
            for ln in p["lines"]:
                if not ln["bold"] or ln["size"] < self.body + 0.6:
                    continue
                m = NUMBERED.match(ln["text"].strip())
                if not m or (m.group(4) and not re.match(r"[A-Za-z஀-௿(‘'\"]", m.group(4))):
                    continue
                (subs if m.group(3) else nums)[ln["size"]] += 1
        if not nums:  # numbered headings set in bold at the body size (seen in a science book)
            for p in self.pages:
                for ln in p["lines"]:
                    m = NUMBERED.match(ln["text"].strip())
                    if ln["bold"] and abs(ln["size"] - self.body) < 0.6 and m and not m.group(3) and m.group(4) \
                            and re.match(r"[A-Za-z஀-௿]", m.group(4)) and len(ln["text"].split()) <= 10:
                        nums[ln["size"]] += 1
            if sum(nums.values()) < 10:
                nums = Counter()
        size = nums.most_common(1)[0][0] if nums else None
        sub = subs.most_common(1)[0][0] if subs else None
        if size is None:
            c: Counter = Counter(ln["size"] for p in self.pages for ln in p["lines"]
                                 if ln["bold"] and self.body + 1.5 <= ln["size"] <= self.body + 6
                                 and 1 <= len(ln["text"].split()) <= 10)
            size = c.most_common(1)[0][0] if c else self.body + 2
        return {"section": size, "subsection": sub, "numbered": bool(nums)}

    def is_section_style(self, ln: dict) -> bool:
        return ln["bold"] and abs(ln["size"] - self.style["section"]) <= 0.6

    # ---- output helpers --------------------------------------------------------------------
    def new_unit(self, title: str, page_no, printed_no: Optional[int] = None) -> None:
        self.flush()
        no = len(self.units) + 1
        title = _title_case(title.replace("\ufffd", "").strip()) if title else ""
        prev = self.units[-1] if self.units else None
        if self.subject == "social" and printed_no == 1 and prev and prev.get("part") == self.part_name \
                and self.part_name and (prev.get("printed_no") or 0) >= 1:
            # unit 1 again with no divider page found: the next part of the book has begun
            names = [ta if self.medium == "ta" else en for en, ta, _p in SOCIAL_PARTS]
            if self.part_name in names and names.index(self.part_name) + 1 < len(names):
                self.part_name = names[names.index(self.part_name) + 1]
        if self.subject == "social" and self.part_name:
            label = f"{self.part_name} {printed_no or no}"
            title = f"{label}: {title}" if title else label
        self.unit = {"no": no, "title": title, "printed_page": page_no, "sections": [],
                     "printed_no": printed_no}
        if self.part_name:
            self.unit["part"] = self.part_name
        self.units.append(self.unit)
        self.section = None
        self.printed_unit = printed_no
        self.mode = "body"

    def new_section(self, title: str, page_no, printed: Optional[str] = None, kind: Optional[str] = None) -> None:
        self.flush()
        u = self.unit
        n = 1 + max([int(s["no"].split(".")[1]) for s in u["sections"]] or [0])
        if printed == "0":
            n = 0
        elif printed and int(printed.split(".")[1]) >= 1:
            n = int(printed.split(".")[1])  # the book's own number: "section 1.3" is 1.3
        sid = f"{self.prefix}-{u['no']}.{n}"
        while any(s["id"] == sid for un in self.units for s in un["sections"]):
            sid += "b"
        no = f"{u['no']}.{n}"
        title = re.sub(r"\s+", " ", title.replace("\ufffd", "")).strip(" *:-–") or "Introduction"
        self.section = {"id": sid, "no": no, "title": title, "chapter": u["no"], "chapter_title": u["title"],
                        "printed_page": page_no,
                        "path": [f"Unit {u['no']} {u['title']}", f"{no} {title}" if n else title], "blocks": []}
        if printed and printed != "0":
            self.section["printed_no"] = printed
        if kind:
            self.section["kind"] = kind
        u["sections"].append(self.section)

    def ensure_section(self, page_no) -> None:
        if self.section is None and self.unit is not None:
            self.new_section("Introduction", page_no, printed="0")

    def flush(self) -> None:
        b = self.block
        if b and self.section is not None:
            text = _join(b["lines"])
            if text:
                block = {"type": b["type"], "text": text, "printed_page": b["page"], "subsection": b["sub"]}
                if b.get("title"):
                    block["title"] = b["title"]
                self.section["blocks"].append(block)
        self.block = None

    def start_block(self, btype: str, page_no, sub: Optional[str], title: Optional[str] = None,
                    lines: Optional[list] = None) -> None:
        self.flush()
        self.block = {"type": btype, "page": page_no, "sub": sub, "title": title, "lines": list(lines or [])}

    def add_line(self, ln: dict, page_no) -> None:
        if self.section is None:
            if self.subject in ("english", "tamil"):
                return  # before the first part (unit page, learning outcomes)
            self.ensure_section(page_no)
        b = self.block
        if b is None or b["page"] != page_no:
            prev = b or {"type": "text", "sub": None, "title": None}
            self.start_block(prev["type"], page_no, prev["sub"], prev.get("title"))
        self.block["lines"].append(ln)

    # ---- the run -----------------------------------------------------------------------------
    def run(self) -> dict:
        openers = {o["index"]: o for o in find_openers(self.pages, self.subject, self.body, self.medium)}
        known = sum(1 for p in self.pages if p.get("printed"))
        if known < 0.5 * len(self.pages):  # page numbers not found in this file: count the PDF pages
            for p in self.pages:
                p["printed"] = p["index"] + 1
        if self.subject == "english":
            self._fix_english_numbers(openers)
        for page in self.pages:
            op = openers.get(page["index"])
            self.page(page, op)
        self.flush()
        self._finish()
        return {"book_id": self.book_id, "class": self.klass, "term": self.term, "medium": self.medium,
                "subject": self.subject, "heading_style": ["", self.style["section"]],
                "body_size": self.body, "units": self.units, "glossary": [], "glossary_en": [],
                "exercises": []}

    def _fix_english_numbers(self, openers: dict) -> None:
        """Unit numbers of English part openers: from the page, else the run of parts."""
        cur = 0
        for i in sorted(openers):
            o = openers[i]
            if o["kind"] not in ("part", "unit-page"):
                continue
            n = o.get("no")
            if o["kind"] == "unit-page":
                cur = n or cur + 1
                o["no"] = cur
                continue
            if n is None or n > cur + 1 or n < cur:
                n = cur + 1 if (o.get("label") in (None, "Prose") and (n is None or n > cur + 1)) else cur
            o["no"] = max(n, 1)
            cur = o["no"]

    def page(self, page: dict, op: Optional[dict]) -> None:
        pno = page["printed"]
        self._height = page["height"]
        if op is not None:
            kind = op["kind"]
            if kind == "divider":
                self.flush()
                self.part_name = op["part"]
                self.mode = "front"
                return
            if kind == "end":
                self.flush()
                self.mode = "end"
                return
            if kind == "contents":
                return
            if kind == "unit":
                self.new_unit(op["title"], pno, op.get("no"))
            elif kind == "unit-page":
                if self.unit is None or self.unit.get("printed_no") != op["no"]:
                    self.new_unit("", pno, op["no"])
                return
            elif kind == "theme":
                if self.unit is None or self.unit.get("printed_no") != op["no"]:
                    self.new_unit(op["title"], pno, op["no"])
                self.section = None
                self.mode = "skip"  # learning outcomes until the first part
                return
            elif kind == "part":
                if self.unit is None or self.unit.get("printed_no") != op["no"]:
                    self.new_unit(op["title"] if self.subject == "tamil" else "", pno, op["no"])
                label = op.get("label")
                same = self.section is not None and self.unit["sections"] and \
                    re.sub(r"\s*\([^)]*\)$", "", self.section["title"]) == op["title"]
                if same:  # the unit page and the part page carry the same title
                    if label and self.subject == "english" and not self.section.get("kind", "").startswith(
                            ("prose", "poem", "supp", "drama", "play")):
                        self.section["title"] = f"{op['title']} ({label})"
                        self.section["kind"] = label.lower()
                        self.section["path"][-1] = f"{self.section['no']} {self.section['title']}"
                    self.mode = "body"
                elif self.subject == "tamil":
                    kind_name, label_text = label if label else (None, None)
                    title = f"{op['title']} ({label_text})" if label_text else op["title"]
                    self.new_section(title, pno, kind=kind_name or "lesson")
                else:
                    title = f"{op['title']} ({label})" if label else op["title"]
                    self.new_section(title, pno, kind=(label or "lesson").lower())
                self.mode = "body"
        if self.unit is None or self.mode in ("front", "end"):
            return
        items = page_items(page)
        pending_heading: list[dict] = []
        for it in items:
            if it["kind"] == "line" and op is not None and op["kind"] in ("unit", "part") and \
                    self._is_opener_line(it["line"], op):
                continue
            if it["kind"] == "line" and self.mode in ("body", "skip") and self._heading_candidate(it["line"]):
                if pending_heading and self._continues(pending_heading[-1], it["line"]):
                    pending_heading.append(it["line"])
                    continue
                if pending_heading:
                    self.heading(pending_heading, pno)
                pending_heading = [it["line"]]
                continue
            if pending_heading:
                self.heading(pending_heading, pno)
                pending_heading = []
            self.item(it, pno)
        if pending_heading:
            self.heading(pending_heading, pno)
        self.flush()

    def _is_opener_line(self, ln: dict, op: dict) -> bool:
        t = ln["text"].strip()
        if ln["bbox"][1] > 0.42 * self._height and ln["size"] < self.body + 3:
            return False
        if t and (t in op.get("title", "") and ln["size"] >= self.body + 3):
            return True
        if _marker(ln)[0] or (re.fullmatch(r"\d{1,2}", t) and ln["size"] >= 14) or tamil_number(t):
            return True
        if self.subject == "english" and _norm(t) in ENGLISH_PARTS:
            return True
        if self.subject == "tamil" and len(t) <= 24 and any(re.search(p, t) for _k, p in TAMIL_PARTS) \
                and 12.5 <= ln["size"] <= 18:
            return True
        return False

    def _heading_candidate(self, ln: dict) -> bool:
        t = ln["text"].strip()
        if not ln["bold"] or len(t.split()) > 14 or not t:
            return False
        return self.is_section_style(ln) and self.subject in ("maths", "social", "science")

    def _continues(self, prev: dict, ln: dict) -> bool:
        gap = ln["bbox"][1] - prev["bbox"][3]
        if NUMBERED.match(ln["text"].strip()) and NUMBERED.match(prev["text"].strip()) and \
                NUMBERED.match(prev["text"].strip()).group(4):
            return False
        return -3 <= gap <= 1.0 * ln["size"] and abs(ln["size"] - prev["size"]) <= 0.6 \
            and abs(ln["bbox"][0] - prev["bbox"][0]) <= 60

    def heading(self, lines: list[dict], pno) -> None:
        """A run of section-style lines: a numbered section, or (books without numbers) a bold one."""
        text = re.sub(r"\s+", " ", " ".join(ln["text"].strip() for ln in lines)).strip()
        if ACTIVITY_RE.match(text) or MORE_ACTIVITY.match(text) or NOTE_RE.match(text) or FACT_RE.match(text) \
                or EXAMPLE_RE.match(text) or EXERCISE_RE.match(text) or SKIP_RE.match(text) \
                or LEARNING_RE.match(text):
            for ln in lines:
                self.item({"kind": "line", "line": ln, "col": 0, "bbox": ln["bbox"]}, pno)
            return
        num = re.search(r"(?<![\d.])(\d{1,2})\s*\.\s*(\d{1,2})(?:\s*\.\s*(\d{1,2}))?(?![\d.]*\d)\s*\.?", text)
        if num and text.find(num.group(0)) > 0:  # "Human Enquiries into 1.2 the Past": number first
            text = num.group(0) + " " + (text[:num.start()] + text[num.end():]).strip()
        m = NUMBERED.match(text)
        if self.mode == "skip" and not m and self.style["numbered"]:
            return  # a bold line inside a skipped panel
        self.mode = "body"
        if m and m.group(4) and not m.group(3) and (self.printed_unit is None or int(m.group(1)) == self.printed_unit):
            self.new_section(m.group(4), pno, printed=f"{m.group(1)}.{m.group(2)}")
            return
        if m and m.group(3) and m.group(4):
            self.ensure_section(pno)
            self.start_block("text", pno, f"{m.group(1)}.{m.group(2)}.{m.group(3)} {m.group(4)}")
            return
        if not self.style["numbered"] and not m and re.match(r"[A-Za-z஀-௿]", text) and len(text.split()) <= 12:
            if re.match(r"^(introduction|அறிமுகம்)$", text, re.I):
                if self.section is None:
                    self.new_section("Introduction", pno, printed="0")
                return
            self.new_section(text, pno)
            return
        # a section-size bold line that is not a section: a sub-heading
        self.ensure_section(pno)
        self.start_block("text", pno, text)

    def item(self, it: dict, pno) -> None:
        if it["kind"] == "table":
            if self.mode == "body":
                self.ensure_section(pno) if self.subject in ("maths", "social", "science") else None
                if self.section is not None:
                    self.flush()
                    self.section["blocks"].append({"type": "table", "text": _table_text(it["rows"]),
                                                   "printed_page": pno,
                                                   "subsection": self.block["sub"] if self.block else None})
            return
        if it["kind"] == "box":
            if self.mode != "body" or self.section is None and self.subject in ("english", "tamil"):
                return
            lines = sorted(it["lines"], key=lambda l: (l["bbox"][1], l["bbox"][0]))
            first = lines[0]["text"].strip()
            if EXAMPLE_RE.match(first):
                kind, title = "example", first
            elif NOTE_RE.match(first):
                kind, title = "do-you-know", first
            elif MORE_ACTIVITY.match(first):
                kind, title = "activity", first
            else:
                kind, title = _box_kind(lines)
            self.ensure_section(pno)
            sub = self.block["sub"] if self.block else None
            prev_type = self.block["type"] if self.block else "text"
            self.flush()
            text = _join(lines)
            if text:
                self.section["blocks"].append({"type": kind, "text": text, "printed_page": pno,
                                               "subsection": sub, "title": title})
            self.block = {"type": prev_type, "page": pno, "sub": sub, "title": None, "lines": []}
            return
        ln = it["line"]
        t = ln["text"].strip()
        if it["kind"] == "figure":
            if self.mode == "body" and self.section is not None and len(t.split()) >= 4 and ln["size"] >= 9:
                self.flush()
                self.section["blocks"].append({"type": "figure-caption", "text": t, "printed_page": pno,
                                               "subsection": None})
            return
        strong = ln["bold"] or ln["size"] >= self.body + 1.5
        short = len(t.split()) <= 10
        if strong and short and (SKIP_RE.match(t) or LEARNING_RE.match(t)):
            self.flush()
            self.mode = "skip"
            return
        if self.mode == "skip":
            if strong and short and not SKIP_RE.match(t) and (ln["size"] >= self.body + 1 or self.subject == "tamil"):
                self.mode = "body"
            else:
                return
        if strong and EXERCISE_RE.match(t):
            self.start_block("exercise", pno, t, t, [ln])
            return
        if strong and EXAMPLE_RE.match(t):
            self.start_block("example", pno, self.block["sub"] if self.block else None, t, [ln])
            return
        if strong and SOLUTION_RE.match(t) and self.block and self.block["type"] == "example":
            self.add_line(ln, pno)
            return
        if strong and short and (MORE_ACTIVITY.match(t) or ACTIVITY_RE.match(t)):
            self.start_block("activity", pno, self.block["sub"] if self.block else None, t, [ln])
            return
        if strong and short and (NOTE_RE.match(t) or FACT_RE.match(t)):
            self.start_block("do-you-know", pno, self.block["sub"] if self.block else None, t, [ln])
            return
        if self.subject == "english" and strong and re.match(r"^grammar\b", t, re.I) and self.unit is not None \
                and ln["size"] >= self.body + 1.5:
            rest = re.sub(r"^grammar\s*[-–:]*\s*", "", t, flags=re.I)
            self.new_section(f"Grammar: {rest}" if rest else "Grammar", pno, kind="grammar")
            self.start_block("text", pno, "Grammar")
            return
        if strong and short and self._subheading(ln) and self.section is not None:
            if self.block and self.block["type"] in ("example", "exercise") and ln["size"] < self.body + 1:
                self.add_line(ln, pno)  # "Solution", "(i)" inside an example or exercise
                return
            s = self.section
            if s.get("kind") == "grammar" and s["title"] == "Grammar" and not s["blocks"] \
                    and not (self.block and self.block["lines"]) and len(t) <= 40:
                s["title"] = f"Grammar: {t}"  # "Grammar" then "Preposition"
                s["path"][-1] = f"{s['no']} {s['title']}"
            self.start_block("text", pno, t)
            return
        self.add_line(ln, pno)

    def _subheading(self, ln: dict) -> bool:
        t = ln["text"].strip()
        if not ln["bold"] and ln["size"] < self.body + 1.5:
            return False
        if t.endswith((".", ",", ";")) or t[:1].islower():
            return False
        if self.block and self.block["lines"]:
            prev = self.block["lines"][-1]["text"].rstrip()
            if not prev.endswith((".", "?", "!", ":")) and abs(ln["bbox"][1] - self.block["lines"][-1]["bbox"][3]) < 4 \
                    and ln["size"] <= self.body + 0.6:
                return False  # bold words inside a running sentence
        return True

    def _finish(self) -> None:
        printed = [p["printed"] for p in self.pages]
        for u in self.units:
            for s in u["sections"]:
                s["blocks"] = [b for b in s["blocks"] if b["text"].strip()]
                s["chapter_title"] = u["title"]
                s["path"][0] = f"Unit {u['no']} {u['title']}"
            secs = u["sections"]
            if len(secs) >= 2 and secs[0]["no"].endswith(".0") and (re.match(
                    r"^(introduction|அறிமுகம்)$", secs[1]["title"], re.I)
                    or sum(len(b["text"]) for b in secs[0]["blocks"]) < 300):
                secs[1]["blocks"] = secs[0]["blocks"] + secs[1]["blocks"]  # the opener page's text
                secs[1]["printed_page"] = secs[0]["printed_page"] or secs[1]["printed_page"]
                del secs[0]
            # sections that hold nothing (a heading straight after another) are dropped
            u["sections"] = [s for s in u["sections"] if s["blocks"] or s.get("kind") in ("prose", "poem")]
            if not u["title"]:
                parts = [re.sub(r"\s*\([^)]*\)$", "", s["title"]) for s in u["sections"]
                         if s.get("kind") in ("prose", "poem", "supplementary", "drama", "play", "lesson")]
                u["title"] = " / ".join(parts[:3]) if parts else (u["sections"][0]["title"] if u["sections"] else "")
                for s in u["sections"]:
                    s["chapter_title"] = u["title"]
                    s["path"][0] = f"Unit {u['no']} {u['title']}"
            if u["printed_page"] is None:
                u["printed_page"] = next((s["printed_page"] for s in u["sections"] if s["printed_page"]), None)
            if u["printed_page"] is None:
                u["printed_page"] = next((x for x in printed if x), None)
        self.units = [u for u in self.units if u["sections"]]
        for i, u in enumerate(self.units, 1):  # numbered 1..N after dropping empty openers
            if u["no"] != i:
                old = u["no"]
                u["no"] = i
                for s in u["sections"]:
                    n = s["no"].split(".", 1)[1]
                    s["no"] = f"{i}.{n}"
                    s["id"] = f"{self.prefix}-{i}.{n}"
                    s["chapter"] = i
                    s["path"] = [f"Unit {i} {u['title']}", f"{i}.{n} {s['title']}" if n != "0" else s["title"]]
                del old
        seen: set = set()
        for u in self.units:
            for s in u["sections"]:
                while s["id"] in seen:
                    s["id"] += "b"
                seen.add(s["id"])


def build_subject_structure(extracted: dict, *, klass: int, term: Optional[int], medium: str, book_id: str,
                            subject: str) -> dict:
    return SubjectBuilder(extracted, klass=klass, term=term, medium=medium, book_id=book_id,
                          subject=subject).run()


def report(structure: dict) -> dict:
    """Units found, pages covered and empty sections, for a quick check against the contents."""
    units = structure["units"]
    pages = sorted({b["printed_page"] for u in units for s in u["sections"] for b in s["blocks"]
                    if b.get("printed_page")})
    return {"units": len(units), "sections": sum(len(u["sections"]) for u in units),
            "pages_with_text": len(pages), "first_page": pages[0] if pages else None,
            "last_page": pages[-1] if pages else None,
            "empty_sections": [s["id"] for u in units for s in u["sections"] if not s["blocks"]],
            "titles": [f"{u['no']} {u['title']} (p{u['printed_page']}, {len(u['sections'])} sections)" for u in units]}
