# All subjects: ingest, book map and figures

## One command per subject and class

```
python -E -m app.book.ingest --subject maths --class 9 [--medium en|ta] [--term 1] [--source DIR]
                             [--force] [--no-figures] [--no-index] [--models e5,minilm]
```

Run it from the repo root (never from inside the download folder; `-E` ignores the PYTHON*
environment). PDFs are read from the main checkout's `data/source/` (MANIFEST.json entries with a
`subject` field, or files named `classNN_<subject>_EM|TM[_termN].pdf`). For each book it:

1. verifies the title page (Government of Tamil Nadu, SCERT, class, term, subject word; the medium
   check is skipped for the English and Tamil language books),
2. extracts the text with PyMuPDF dict mode (superscripts written as `^`, so `x^2`, `10^-3`),
3. builds units and sections with printed pages, and chunks for search,
4. parses the exercises (`data/exercises/<book>.json`; maths sets like "Exercise 2.3" become
   unit 2, part 3, with the sums as numbered questions),
5. crops the page figures to `data/figures/<book>/<page>-<n>.webp` (images and vector drawings
   at 2x; decorations, margins and text panels skipped),
6. rebuilds `data/booktree.json` (titles and printed pages only, keyed class -> subject -> unit
   -> medium; books not parsed here are kept) and the local search index.

Units and sections (step 3) come from `app/book/structure.py` for Science and from
`app/book/subjects.py` for the other subjects, which first finds every unit and part opener page:

| subject | unit | section |
|---|---|---|
| maths | opener page with a big chapter number (40-62 pt) and the title | numbered heading `1.3 ...` (the book's own number); `1.3.2 ...` is a sub-heading; Example, Activity, Thinking Corner, Note and `Exercise 1.1` stay in the text as typed blocks |
| social | `Unit - 3`, `UNIT 3`, `அலகு - 1` or a big number, after a HISTORY / GEOGRAPHY / CIVICS / ECONOMICS divider; units are numbered 1..N through the book and titled `History 2: ...` (`printed_no` keeps the book's number) | numbered heading, or a bold heading in books without numbers |
| english | `Unit N` or a big unit number on a Prose / Poem / Supplementary / Drama opener | every part (`Title (Prose)`) and every Grammar lesson |
| tamil | the இயல் theme page (with கற்றல் நோக்கங்கள்) | every part opener: `Title (கவிதைப் பேழை)`, உரைநடை உலகம், விரிவானம், கற்கண்டு |

Lines of one printed row are joined left to right with powers as `x^2`, indices as `a_1` and
stacked fractions as `6/7`. Section ids carry the subject (`c9-mat-1.3`, `c6-eng-t1-2.1`) so
they never clash with Science (`c9-1.3`). The English and Tamil books have medium `both`: they
are listed, searched and looked up for English- and Tamil-medium students alike.

It makes no LLM call and changes nothing for a PDF whose SHA-256 is unchanged. Only
`data/booktree.json` is committed; the book text, exercises, figures and index stay local
(git-ignored). Book ids: `c09-mat-en`, `c06-sci-ta-t2` (sci, mat, soc, eng, tam).

## Voice tools

`map_text` (the book map in the system instruction) always lists the class's subjects (a subject
with no book says "book coming soon") and the units of the subject being discussed.
`list_units`, `open_unit`, `open_topic`, `get_page`, `search_book` and `find_exercise` take a
`subject` (science, maths, social, english, tamil; default science). `find_exercise` also takes
`exercise` for maths: "exercise 2.3, 5th sum" is `{"exercise": "2.3", "q_no": 5}` and returns
the sum with its `(i)`, `(ii)` parts (`match.parts`). `GET /api/exercises` takes `subject=` and
`exercise=2.3` (with `q=5`) the same way; unit, part and q lookups are unchanged. A subject with no book
answers `{"found": false, "coming_soon": true, "note": "...answer from general knowledge"}`.

## Routes (signed-in student, own class or lower)

`GET /api/book/units?class=&medium=&subject=`

```json
{"class": 9, "subject": "science",
 "units": [{"unit_no": 1, "title": "...", "page": 1, "term": null, "has_pack": true}],
 "subjects": [{"subject": "science", "available": true}, {"subject": "maths", "available": false}]}
```

Every unit is listed, with or without a topic pack.

`GET /api/figures?page=&class=&subject=&medium=`

```json
{"available": true, "class": 8, "subject": "science", "page": 12,
 "figures": [{"url": "/api/figures/c08-sci-en/12-1.webp", "page": 12, "n": 1, "book_id": "c08-sci-en"}]}
```

`{"available": false, ...}` when the figures are not built on this server.

`GET /api/figures/{book_id}/{file}` serves one figure (`image/webp`); 403 above the student's
class, 404 for any other name.

Answer cards (the tools' cards and the explanation ladder's `AnswerCard`) carry
`figures: [{url, page}]` for the book pages they cite.
