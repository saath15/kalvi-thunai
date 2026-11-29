# Retrieval API (app/book)

Stable entry points for other packages (for example app/explain). None of them needs a key or
the network.

```python
from app.book.index import get_retriever
from app.book.doubt import in_book

r = get_retriever()            # best index available: BookIndex ("full") or PackIndex ("packs-only"), or None
r.mode                         # "full" | "packs-only"
hits = r.search("acid rain eppadi varudhu", k=5, classes=[8, 7, 6], medium="en")
gate = in_book(r, "acid rain eppadi varudhu", classes=[8])
```

## `search(query, k=5, *, classes=None, klass=None, medium=None) -> list[dict]`

Hybrid retrieval: BM25 (SQLite FTS5, porter) and dense vectors (multilingual-e5-small, cosine),
fused with reciprocal rank fusion. Tanglish and Tamil words are mapped to English terms through
the books' glossaries first.

- `classes`: a list, e.g. `[8, 7, 6]`, to reach lower classes for prerequisite gaps. `klass` is a
  single class. Leave both out for no filter.
- `medium`: `"en"` or `"ta"` (Tamil-medium chunks exist only in the full index).

Each hit is a dict: `chunk_id`, `score` (RRF), `cos`, `bm25_rank`, `vector_rank`,
`printed_page`, `section_id`, `section_path`, `class`, `term`, `medium`, `type`, `text`,
`index`. In packs-only mode `text` is a key idea plus its one-sentence evidence, `type` is
`"key-idea"`, and `chunk_id` is the idea id. The idea's source chunk is in `r.chunk(id)["source_chunk"]`.

Lower-level methods: `r.hybrid(query, k, pool, klass, medium, classes)` returns `Hit` objects.
`r.bm25(...)` and `r.vector(...)` take the same filters. `r.chunk(id)` returns the full record.

## `in_book(index, question, *, classes=None, klass=None, medium=None) -> dict`

Says whether the question is answered by the book: `{"in_book", "coverage", "cos", "index", "hits"}`.
The rule is coverage of the query's content words in the top chunks >= 0.34 and cosine >= 0.80
(full) or 0.76 (packs-only). It is calibrated in docs/eval.md, where you can see it is a weak
gate on its own. Pair it with the model's NOT_IN_BOOK answer and the grounding check.

## Packs and topics

`app.book.store.BookStore(data_dir)`: `.topics` (teachable topics), `.pack(topic_id)` (full pack,
loaded once into memory), `.find_topics(retriever, speech, k=3, klass=None)` (topic cards for free
speech), `.topic_for_chunk(chunk)`.

Pack fields: `key_ideas[]` (`id, en, ta, probe_ta, terms, evidence` = one verbatim book sentence
picked by code, `chunk_id, page, evidence_score`), `terms[]`, `probes[]`, `prerequisites[]`
(`section_id`, which can be in a lower class, plus `reason, evidence, chunk_id, class, title_en`),
`exercise_questions[]` (the book's own), `story_bank[]` (`approved:false`, `audio:null`), and
`provenance` (source chunks, model, prompt version, dropped items, `needs_proofreading`).

## HTTP

All under /api and for a signed-in student (own class and lower): `GET /api/topics?class=&medium=`,
`GET /api/topics/find?q=&class=`, `GET /api/topics/{id}`,
`GET /api/search?q=&k=&class=&medium=` (at most 5 short passages),
`POST /api/doubt {"question", "stream"}` (class and medium come from the profile).
Search-type responses carry `"index": "full" | "packs-only"`, plus a `note` in packs-only mode.
There is no upload endpoint: books are added by the admin CLI (`python -I scripts/book.py ingest ...`).
