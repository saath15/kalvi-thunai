"""Turn extracted pages into unit > section > subsection with typed blocks.

The TN State Board science books share a skeleton but not a style sheet, so the heading style is
learned per book: the most common (font, size) of bold lines that look like "1.2 Title" is the
section-heading style. Seen so far:
  Class 6 term books  Tahoma-Bold 14pt sections, unnumbered 14pt subsections ("Leaf"), boxed
                      activities, "Points to Remember", "Evaluation", bilingual glossary at the end
  Class 8             Verdana-Bold 12pt sections and "1.2.1" subsections, unboxed "Activity N",
                      per-unit English GLOSSARY (term + meaning), "TEXTBOOK EXERCISES", and a
                      Tamil - English glossary at the end of the book
Unit openers: a "Unit"/"U N I T" line (>= 14pt), a big unit number, and the title.

Block types: text | activity | do-you-know | figure-caption | table | glossary |
exercise-question | summary  (summary = "Points to Remember", kept but not indexed).
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Optional

SECTION_RE = re.compile(r"^(\d{1,2})\s*\.\s*(\d{1,2})\s*\.?\s+(\S.*)$")
SUBSEC_RE = re.compile(r"^(\d{1,2})\s*\.\s*(\d{1,2})\s*\.\s*(\d{1,2})\s*\.?\s+(\S.*)$")
PART_RE = re.compile(r"^([IVX]{1,5})\s*\.\s*(.*)$")
QNUM_RE = re.compile(r"^(\d{1,2})\s*[.)]\s*(.*)$")
OPTION_RE = re.compile(r"^[a-dA-D]\s*[).]\s+")
BULLET_RE = re.compile(r"^[•●▪&\-]\s*")
ACTIVITY_RE = re.compile(r"^(activity|think|explore|try it|test yourself|let us|lets|"
                         r"what can you|field|project|hots|discuss|செயல்பாடு)", re.I)
FACT_RE = re.compile(r"^(do you know|fact file|fast facts|more to know|did you know|info bits|"
                     r"fact|know the|science today|note|உங்களுக்குத் தெரியுமா|மேலும் அறிந்து)", re.I)
SKIP_RE = re.compile(r"^(ict corner|reference books?|internet resources|web ?links?|concept map|"
                     r"learning objectives|கற்றல் நோக்கங்கள்|கருத்து வரைபடம்|இணைய வளங்கள்|"
                     r"மேற்கோள் நூல்கள்|தகவல் தொடர்பு தொழில்நுட்பம்)\s*:?$", re.I)
INTRO_RE = re.compile(r"^(introduction|அறிமுகம்)$", re.I)
SUMMARY_RE = re.compile(r"^(points\s+to\s+remember|நினைவில்)", re.I)
EVAL_RE = re.compile(r"^(evaluation|textbook exercises?|exercises?\b|மதிப்பீடு|பாடநூல் வினாக்கள்)", re.I)
GLOSS_RE = re.compile(r"^(glossary|கலைச்சொற்கள்|சொல்லடைவு|சொற்களஞ்சியம்)$", re.I)

QUERY_PARTS = re.compile(r"(choose|fill|true|false|word|brief|detail|answer|question|"
                         r"higher order|hots|give example|reason|explain|problem|solve|consider)", re.I)
NON_QUERY_PARTS = re.compile(r"match|analog|grid|web|table|arrange|odd one|sequence|debate|trip|"
                             r"project|crossword|puzzle", re.I)
TAMIL = re.compile(r"[஀-௿]")
SMALL_WORDS = {"and", "of", "the", "in", "to", "a", "an", "for", "on", "around"}


def _center(b):
    return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)


def _inside(b, r, pad=2.0):
    cx, cy = _center(b)
    return r[0] - pad <= cx <= r[2] + pad and r[1] - pad <= cy <= r[3] + pad


def _col(b, mid):
    if b[2] <= mid + 15:
        return 0
    if b[0] >= mid - 15:
        return 1
    return -1  # spans both columns


def heading_style(pages: list[dict]) -> tuple[str, float]:
    c = Counter((ln["font"], ln["size"]) for p in pages for ln in p["lines"]
                if ln["bold"] and SECTION_RE.match(ln["text"]))
    if not c:
        return ("", 14.0)
    return c.most_common(1)[0][0]


def _title_case(t: str) -> str:
    if t.upper() != t or TAMIL.search(t):
        return t
    words = t.lower().split()
    return " ".join(w if (i and w in SMALL_WORDS) else w.capitalize() for i, w in enumerate(words))


def _clean_lines(page: dict) -> list[dict]:
    H = page["height"]
    out = []
    for ln in page["lines"]:
        b, t = ln["bbox"], ln["text"]
        if ln["size"] <= 6.5 or b[1] > H * 0.955:
            continue  # print-shop footer
        if "tntextbooks" in t.lower() or ("textbooksonline" in t.lower() and b[1] < H * 0.06):
            continue  # watermark of the mirror copy
        if b[1] > H * 0.9 and ln["size"] <= 10.5:
            continue  # running footer: page number and unit name
        if re.fullmatch(r"\d{1,3}", t) and (b[1] > H * 0.88 or b[3] < H * 0.06):
            continue
        if "�" in t and not TAMIL.search(t):
            t = t.replace("�", " ")  # unmapped bullet glyph in English text
        if re.search(r"[\x00-\x1f\x7f]", t) or "  " in t:
            t = re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f]", " ", t)).strip()
            if not t:
                continue
            ln = {**ln, "text": t}
        out.append(ln)
    return out


def _ordered_items(page: dict) -> list[dict]:
    """Lines, boxes and tables of one page in reading order (bands x columns x y)."""
    mid = page["width"] / 2
    lines = _clean_lines(page)
    items: list[dict] = []
    used = set()
    for t in page.get("tables", []):
        members = [i for i, ln in enumerate(lines) if _inside(ln["bbox"], t["bbox"])]
        used.update(members)
        items.append({"kind": "table", "bbox": t["bbox"], "rows": t["rows"]})
    boxes = sorted(page.get("boxes", []), key=lambda r: (r[2] - r[0]) * (r[3] - r[1]))
    for r in boxes:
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
    for it in items:
        it["col"] = _col(it["bbox"], mid)
    cuts = sorted(it["bbox"][1] for it in items if it["col"] == -1)

    def key(it):
        y = it["bbox"][1]
        band = sum(1 for c in cuts if c <= y)
        return (band, 0 if it["col"] == -1 else 1 + it["col"], y, it["bbox"][0])

    return sorted(items, key=key)


def _box_kind(lines: list[dict]) -> tuple[str, str]:
    first_bold = next((ln["text"] for ln in lines if ln["bold"]), lines[0]["text"])
    if FACT_RE.match(first_bold):
        return "do-you-know", first_bold
    if ACTIVITY_RE.match(first_bold):
        return "activity", first_bold
    if sum(len(ln["text"].split()) for ln in lines) < 25:
        return "figure-caption", first_bold  # speech bubbles and labelled pictures
    return "do-you-know", first_bold


def _join(lines: list[dict]) -> str:
    out = ""
    for ln in lines:
        t = BULLET_RE.sub("", ln["text"]) if BULLET_RE.match(ln["text"]) else ln["text"]
        if not t:
            continue
        if out.endswith("-") and not out.endswith(" -"):
            out += t
        else:
            out = f"{out} {t}" if out else t
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f]", " ", out)).strip()


def _table_text(rows: list[list[str]]) -> str:
    head = rows[0]
    out = []
    for r in rows[1:]:
        cells = [f"{h}: {c}" if h and c else c for h, c in zip(head, r) if c]
        if cells:
            out.append("; ".join(cells) + ".")
    return " ".join(out) if out else " | ".join(head)


def _is_subheading(ln: dict) -> bool:
    t = ln["text"].strip()
    if not ln["bold"] or ln["size"] < 11 or not t:
        return False
    words = t.split()
    if len(words) <= 4 and t.endswith(":"):
        return True
    return len(words) <= 10 and (t[0].isupper() or t[0].isdigit() or bool(TAMIL.match(t))) \
        and not t.endswith((".", ",", ";", ":"))


def para_continues(para: list[dict], ln: dict) -> bool:
    """A bold line that finishes the previous sentence is inline emphasis, not a heading."""
    if not para:
        return False
    prev = para[-1]["text"].rstrip()
    return not prev.endswith((".", "?", "!", ":")) and ln["text"][:1].islower()


class _Builder:
    def __init__(self, extracted: dict, klass: int, term: Optional[int], medium: str, book_id: str):
        self.pages = extracted["pages"]
        self.klass, self.term, self.medium, self.book_id = klass, term, medium, book_id
        self.prefix = f"c{klass}" + (f"-t{term}" if term else "")
        self.hs_font, self.hs_size = heading_style(self.pages)
        self.numbered_units = {int(m.group(1)) for p in self.pages for ln in p["lines"]
                               if ln["bold"] and (m := SECTION_RE.match(ln["text"]))}
        self.units: list[dict] = []
        self.glossary: list[dict] = []      # bilingual en/ta pairs
        self.glossary_en: list[dict] = []   # per-unit English term + meaning
        self.exercises: list[dict] = []
        self.unit: Optional[dict] = None
        self.section: Optional[dict] = None
        self.mode = "front"
        self.sub: Optional[str] = None
        self.para: list[dict] = []
        self.para_page = None
        self.part: Optional[str] = None
        self.question: Optional[dict] = None
        self.last_heading: Optional[dict] = None
        self.box: Optional[dict] = None     # unboxed "Activity N" collecting lines
        self.prev_line: Optional[dict] = None

    # ---- helpers ------------------------------------------------------------------------
    def is_heading(self, ln: dict) -> bool:
        if not ln["bold"]:
            return False
        if ln["font"] == self.hs_font and abs(ln["size"] - self.hs_size) <= 0.6:
            return True
        return ln["size"] >= self.hs_size + 1.4 and ln["size"] < 24

    def flush_para(self):
        self.flush_box()
        if self.para and self.section is not None:
            text = _join(self.para)
            if text:
                btype = "summary" if self.mode == "summary" else "text"
                blocks = self.section["blocks"]
                if blocks and blocks[-1]["type"] == btype and blocks[-1].get("subsection") == self.sub \
                        and len(blocks[-1]["text"]) < 1800:
                    blocks[-1]["text"] += " " + text
                else:
                    blocks.append({"type": btype, "text": text, "printed_page": self.para_page,
                                   "subsection": self.sub})
        self.para = []

    def flush_box(self):
        if self.box and self.section is not None:
            text = _join(self.box["lines"])
            if text:
                self.section["blocks"].append({"type": self.box["type"], "text": text,
                                               "printed_page": self.box["page"],
                                               "subsection": self.sub, "title": self.box["title"]})
        self.box = None

    def add_block(self, btype, text, page_no, title=None):
        if self.section is None or not text:
            return
        self.flush_para()
        self.section["blocks"].append({"type": btype, "text": text, "printed_page": page_no,
                                       "subsection": self.sub, **({"title": title} if title else {})})

    def new_section(self, no: str, title: str, page_no, kind: Optional[str] = None):
        self.flush_para()
        u = self.unit
        sid = f"{self.prefix}-{u['no']}.{no}"
        if any(s["id"] == sid for s in u["sections"]):
            sid += "b"
        self.section = {"id": sid, "no": f"{u['no']}.{no}", "title": title, "chapter": u["no"],
                        "chapter_title": u["title"], "printed_page": page_no,
                        "path": [f"Unit {u['no']} {u['title']}",
                                 f"{u['no']}.{no} {title}" if no.isdigit() and no != "0" else title],
                        "blocks": []}
        if kind:
            self.section["kind"] = kind
        u["sections"].append(self.section)
        self.sub = None

    def flush_question(self):
        q = self.question
        if q and q["text"]:
            q["text"] = re.sub(r"\s+", " ", q["text"]).strip()
            self.exercises.append(q)
        self.question = None

    # ---- page handlers ------------------------------------------------------------------
    def unit_opener(self, items) -> Optional[set]:
        lines = [it["line"] for it in items if it["kind"] in ("line", "figure")]
        marks = [ln for ln in lines if re.sub(r"\s+", "", ln["text"]).lower() in ("unit", "அலகு")
                 and ln["size"] >= 14]
        if not marks:
            return None
        nums = [ln for ln in lines if re.fullmatch(r"\d{1,2}", ln["text"].strip()) and ln["size"] >= 24]
        titles = [ln for ln in lines if ln["bold"] and 13.5 <= ln["size"] < 30 and len(ln["text"]) >= 3
                  and re.sub(r"\s+", "", ln["text"]).lower() not in ("unit", "அலகு")
                  and not SKIP_RE.match(ln["text"]) and not SECTION_RE.match(ln["text"])
                  and not INTRO_RE.match(ln["text"])]
        titles.sort(key=lambda l: -l["size"])
        title_lines = []
        if titles:
            top = titles[0]
            title_lines = sorted([ln for ln in titles if abs(ln["size"] - top["size"]) < 0.5
                                  and abs(ln["bbox"][1] - top["bbox"][1]) < 2.6 * top["size"]],
                                 key=lambda l: (l["bbox"][1], l["bbox"][0]))
        self.flush_para()
        self.flush_question()
        no = int(nums[0]["text"]) if nums else (self.units[-1]["no"] + 1 if self.units else 1)
        title = " ".join(ln["text"].strip() for ln in title_lines)
        self.unit = {"no": no, "title": _title_case(title) if title else f"Unit {no}",
                     "printed_page": None, "sections": []}
        self.units.append(self.unit)
        self.section = None
        self.mode = "objectives"
        consumed = {id(m) for m in marks} | {id(n) for n in nums[:1]} | {id(t) for t in title_lines}
        return consumed

    def glossary_page(self, page, items) -> bool:
        texts = [it["line"]["text"] for it in items if it["kind"] == "line"]
        mixed = sum(1 for t in texts if TAMIL.search(t) and re.search(r"[A-Za-z]{3}", t))
        ta = sum(1 for t in texts if TAMIL.search(t))
        en = sum(1 for t in texts if re.search(r"[A-Za-z]{3}", t) and not TAMIL.search(t))
        heading = any(GLOSS_RE.match(t.strip()) for t in texts[:5])
        if self.medium == "en":
            return ta >= 8 and ta >= 0.3 * max(1, len(texts))
        # Tamil medium: a glossary page has both scripts in quantity, or says so
        return (heading and en >= 5) or (mixed + min(ta, en) >= 12 and en >= 0.3 * max(1, len(texts)))

    def run(self) -> dict:
        for page in self.pages:
            self.page(page)
        self.flush_para()
        self.flush_question()
        for u in self.units:
            for s in u["sections"]:
                s["blocks"] = [b for b in s["blocks"] if b["text"].strip()]
            u["printed_page"] = u["printed_page"] or (u["sections"][0]["printed_page"] if u["sections"] else None)
        return {"book_id": self.book_id, "class": self.klass, "term": self.term, "medium": self.medium,
                "heading_style": [self.hs_font, self.hs_size], "units": self.units,
                "glossary": self.glossary, "glossary_en": self.glossary_en, "exercises": self.exercises}

    def page(self, page: dict):
        pno = page["printed"]
        items = _ordered_items(page)
        consumed = self.unit_opener(items)
        if consumed is not None:
            self.unit["printed_page"] = pno
            items = [it for it in items if it["kind"] not in ("line", "figure") or id(it["line"]) not in consumed]
        if self.unit is None:
            return
        if self.glossary_page(page, items):
            self.flush_para()
            self.flush_question()
            self.mode = "glossary"
            self.glossary.extend(parse_bilingual_glossary(page, items))
            return
        if self.mode == "glossary":
            return
        for it in items:
            self.item(it, page, pno)
        self.flush_box()

    def item(self, it, page, pno):
        mode = self.mode
        if it["kind"] == "table":
            if mode == "body":
                self.add_block("table", _table_text(it["rows"]), pno)
            elif mode == "unit-glossary":
                for r in it["rows"]:
                    if len(r) >= 2 and r[0] and r[1]:
                        self.glossary_en.append({"term": r[0], "meaning": " ".join(r[1:]).strip(),
                                                 "unit": self.unit["no"], "printed_page": pno})
            return
        if it["kind"] == "box":
            if mode == "body":
                kind, title = _box_kind(it["lines"])
                self.add_block(kind, _join(it["lines"]), pno, title)
            elif mode == "evaluation":
                for ln in sorted(it["lines"], key=lambda l: (l["bbox"][1], l["bbox"][0])):
                    self.exercise_line(ln, pno)
            return
        if it["kind"] == "figure":
            ln = it["line"]
            if mode == "body" and len(ln["text"].split()) >= 4 and ln["size"] >= 10:
                self.add_block("figure-caption", ln["text"], pno)
            return
        ln = it["line"]
        t = ln["text"].strip()
        heading = self.is_heading(ln)
        keyword = ln["bold"] and ln["size"] >= self.hs_size - 0.6
        if keyword and SKIP_RE.match(t):
            self.flush_para(); self.flush_question()
            self.mode = "skip"
            return
        if keyword and SUMMARY_RE.match(t):
            self.flush_para(); self.flush_question()
            self.new_section("pr", "Points to Remember", pno, kind="summary")
            self.mode = "summary"
            return
        if keyword and GLOSS_RE.match(t):
            self.flush_para(); self.flush_question()
            self.mode = "unit-glossary"
            self.gl_term = None
            return
        if keyword and EVAL_RE.match(t):
            self.flush_para(); self.flush_question()
            self.mode = "evaluation"
            self.part = None
            return
        if mode in ("skip", "summary") and heading and (INTRO_RE.match(t) or (
                (m0 := SECTION_RE.match(t)) and int(m0.group(1)) == self.unit["no"])):
            mode = self.mode = "body"  # a real section heading ends the skipped region
        if mode == "skip":
            return
        if mode == "unit-glossary":
            self.unit_glossary_line(ln, pno)
            return
        if mode == "evaluation":
            self.exercise_line(ln, pno)
            return
        if heading:
            m = SECTION_RE.match(t)
            if m and int(m.group(1)) == self.unit["no"]:
                self.new_section(str(int(m.group(2))), m.group(3).strip(), pno)
                self.mode = "body"
                self.last_heading = ln
                return
            if INTRO_RE.match(t):
                self.new_section("0", "Introduction", pno)
                self.mode = "body"
                self.last_heading = None
                return
            if self.section is not None and self.mode == "body":
                if self.last_heading is not None and self._continues_heading(ln):
                    self.last_heading = ln
                    return
                if ACTIVITY_RE.match(t) or FACT_RE.match(t):
                    self.flush_para()
                    self.box = {"type": "activity" if ACTIVITY_RE.match(t) else "do-you-know",
                                "title": t, "page": pno, "lines": [ln], "col": it["col"]}
                    self.prev_line = ln
                    return
                self.flush_para()
                ms = SUBSEC_RE.match(t)
                self.sub = ms.group(4).strip() if ms else re.sub(r"^\d+\.\s*", "", t)
                self.last_heading = ln if ms else None
                return
        if self.mode == "objectives":
            if self.unit["no"] not in self.numbered_units and not ln["bold"] and ln["size"] >= 11 \
                    and len(t.split()) >= 6 and pno is not None:
                self.new_section("0", self.unit["title"], pno)
                self.section["whole_unit"] = True
                self.mode = "body"
            else:
                return
        if self.section is None:
            return
        if self.box is not None:
            prev = self.prev_line
            gap = ln["bbox"][1] - prev["bbox"][3]
            if it["col"] == self.box["col"] and -2 <= gap <= 1.6 * ln["size"] and not _is_subheading(ln):
                self.box["lines"].append(ln)
                self.prev_line = ln
                return
            self.flush_box()
        if self.mode == "body" and _is_subheading(ln) and not para_continues(self.para, ln):
            self.flush_para()
            self.sub = t
            return
        if not self.para:
            self.para_page = pno
        self.para.append(ln)

    def _continues_heading(self, ln: dict) -> bool:
        """Second line of a wrapped heading ("1.2 International System" + "of Units")."""
        prev = self.last_heading
        if QNUM_RE.match(ln["text"]) or SECTION_RE.match(ln["text"]) or SUBSEC_RE.match(ln["text"]):
            return False
        gap = ln["bbox"][1] - prev["bbox"][3]
        same_row = abs(ln["bbox"][1] - prev["bbox"][1]) < 3
        if not (same_row or -2 <= gap <= 0.9 * ln["size"]) or abs(ln["size"] - prev["size"]) > 0.6:
            return False
        if self.sub and not self.section["blocks"]:
            self.sub = f"{self.sub} {ln['text'].strip()}"
            return True
        if self.section["blocks"] or self.sub:
            return False
        s = self.section
        s["title"] = f"{s['title']} {ln['text'].strip()}".strip()
        s["path"][-1] = f"{s['no']} {s['title']}" if not s["no"].endswith(".0") else s["title"]
        return True

    def unit_glossary_line(self, ln: dict, pno):
        t = ln["text"].strip()
        if ln["bold"]:
            self.gl_term = {"term": t, "meaning": "", "unit": self.unit["no"], "printed_page": pno,
                            "y": ln["bbox"][1]}
            self.glossary_en.append(self.gl_term)
        elif self.gl_term is not None:
            self.gl_term["meaning"] = (self.gl_term["meaning"] + " " + t).strip()
        else:  # "Amount of substance Measure of ..." on one line: cannot split reliably
            self.glossary_en.append({"term": "", "meaning": t, "unit": self.unit["no"], "printed_page": pno})

    def exercise_line(self, ln: dict, pno):
        t = ln["text"].strip()
        m_part = PART_RE.match(t)
        if ln["bold"] and m_part:
            self.flush_question()
            self.part = m_part.group(2).strip() or t
            return
        if ln["bold"] and self.part is not None and self.question is None and not QNUM_RE.match(t) \
                and not self.part.endswith("."):
            self.part = f"{self.part} {t}"  # wrapped part heading
            return
        m_q = QNUM_RE.match(t)
        if m_q and self.part is not None:
            self.flush_question()
            n = len([e for e in self.exercises if e["unit"] == self.unit["no"]]) + 1
            self.question = {
                "id": f"{self.prefix}-{self.unit['no']}-q{n:02d}", "unit": self.unit["no"],
                "part": self.part, "number": int(m_q.group(1)), "text": m_q.group(2).strip(),
                "options": [], "printed_page": pno,
                "usable": bool(QUERY_PARTS.search(self.part)) and not NON_QUERY_PARTS.search(self.part)}
            return
        q = self.question
        if q is not None:
            t = re.sub(r"[\x00-\x1f\x7f]", "", t).strip()
            if OPTION_RE.match(t):
                q["options"].extend(o.strip() for o in re.split(r"\s+(?=[a-dA-D]\)\s)", t) if o.strip())
            elif q["options"]:
                q["options"][-1] += " " + t
            else:
                q["text"] += " " + t


def build_structure(extracted: dict, *, klass: int, term: Optional[int], medium: str,
                    book_id: str) -> dict:
    return _Builder(extracted, klass, term, medium, book_id).run()


# ---- bilingual glossary ------------------------------------------------------------------

def _rows(lines: list[dict]) -> list[list[dict]]:
    rows: list[list[dict]] = []
    for ln in sorted(lines, key=lambda l: (l["bbox"][1] + l["bbox"][3]) / 2):
        cy = (ln["bbox"][1] + ln["bbox"][3]) / 2
        if rows and abs(cy - rows[-1][0]["_cy"]) <= 5:
            rows[-1].append({**ln, "_cy": rows[-1][0]["_cy"]})
        else:
            rows.append([{**ln, "_cy": cy}])
    return [sorted(r, key=lambda l: l["bbox"][0]) for r in rows]


def _join_tamil(parts: list[dict]) -> str:
    out = ""
    prev = None
    for ln in parts:
        t = ln["text"].strip()
        if prev is not None and ln["bbox"][0] - prev["bbox"][2] < 3.5 and abs(ln["_cy"] - prev["_cy"]) < 3:
            out += t  # a word split across spans by the legacy font
        else:
            out = f"{out} {t}" if out else t
        prev = ln
    return out


def _pairs(lines: list[dict], page_no) -> list[dict]:
    entries: list[dict] = []
    pending_en: list[str] = []
    last_y = None
    for row in _rows(lines):
        en_parts, ta_parts = [], []
        for ln in row:
            t = ln["text"].strip()
            if re.fullmatch(r"[\d.\-–\s]*", t):
                continue
            m_rev = re.match(r"^([஀-௿][^A-Za-z]*?)\s*[-–]\s*([A-Za-z].*)$", t)
            if m_rev:  # "உயிரி கொன்றுண்ணிகள் - Bio predators" merged into one line
                ta_parts.append({**ln, "text": m_rev.group(1).strip()})
                en_parts.append(m_rev.group(2).strip())
                continue
            if TAMIL.search(t):
                # "Measuring Tape - அளவு நாடா" or "Cell Phone (செல்போன்)" in one line
                m = re.match(r"^([A-Za-z][^஀-௿]*?)\s*[-–(]\s*(.*)$", t)
                if m and re.search(r"[A-Za-z]{3}", m.group(1)) and not t.startswith("-"):
                    en_parts.append(m.group(1))
                    rest = m.group(2).rstrip(")")
                    if "(" in t and "-" not in t:
                        continue  # parenthesised transliteration, not the meaning
                    ta_parts.append({**ln, "text": rest})
                else:
                    ta_parts.append({**ln, "text": t.strip("-– ")})
            else:
                en_parts.append(t.strip("-– "))
        en = re.sub(r"^\d{1,3}\s*\.\s*", "", " ".join(p for p in en_parts if p)).strip(" -–")
        en = re.sub(r"\s*\([^)]*\)", "", en).strip()
        ta = _join_tamil(ta_parts).strip(" -–")
        cy = row[0]["_cy"]
        close = last_y is not None and cy - last_y < 22
        if en and ta:
            if pending_en and close:
                en = " ".join(pending_en + [en])
            pending_en = []
            entries.append({"en": en, "ta": ta, "printed_page": page_no})
        elif ta and entries and close:
            entries[-1]["ta"] = f"{entries[-1]['ta']} {ta}"
        elif ta and pending_en:
            entries.append({"en": " ".join(pending_en), "ta": ta, "printed_page": page_no})
            pending_en = []
        elif en:
            if entries and close and not pending_en and not re.match(r"^\d", " ".join(en_parts)):
                entries[-1]["en"] = f"{entries[-1]['en']} {en}"
            else:
                pending_en.append(en)
        last_y = cy
    return [e for e in entries if e["en"] and TAMIL.search(e["ta"]) and not TAMIL.search(e["en"])]


def parse_bilingual_glossary(page: dict, items: list[dict]) -> list[dict]:
    """English/Tamil pairs from a glossary page, trying per-column and full-width layouts."""
    lines = [it["line"] for it in items if it["kind"] == "line" and not GLOSS_RE.match(it["line"]["text"].strip())]
    mid = page["width"] / 2
    halves = [[ln for ln in lines if _col(ln["bbox"], mid) in (c, -1)] for c in (0, 1)]
    per_col = _pairs(halves[0], page["printed"]) + _pairs(halves[1], page["printed"])
    full = _pairs(lines, page["printed"])
    return per_col if len(per_col) >= len(full) else full
