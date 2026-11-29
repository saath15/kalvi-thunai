# Retrieval eval (real data only)

Run it with `python -I scripts/book.py eval` (or `python -m app.book eval`). The gated tests in
`tests/book/test_retrieval_eval.py` assert fused recall@5 >= 0.85 on the full index (skipped when
`data/index/` is absent) and >= 0.6 in packs-only mode.

## Queries

| Set | Source | Count (Class 6 t1 + Class 8) |
|---|---|---|
| Exercise questions | The books' own end-of-unit questions (choose, fill in, true/false, answer briefly or in detail, HOTS). Matching, grids, analogies and projects are left out. MCQs are queried as stem + options. | 157 + 639 |
| Tanglish | `data/eval/tanglish.json`: hand-written Tanglish paraphrases of real questions and real section topics, gold set by hand | 10 + 22 |

**Gold labels.** Each usable question was labelled once with the section that answers it: one LLM
call per unit (a free text-model tier, cached), given the unit's section titles, sub-topic titles and
opening text. Questions no section answers get null and are left out. **Spot check:** I checked 40
labels by hand (15 Class 6, 25 Class 8, random sample). 39 were right; 1 was uncertain
(c8-10-q13, "basic material to manufacture urea", labelled 10.2).

**Scoring.** The unit of ranking is the section: chunk hits collapse to their section's best rank.
The student's class is known in the app, so every query is filtered to its class and to English
medium (the Tamil-medium chunks are indexed too, but there are no Tamil-medium gold labels yet).

## Results

Iteration 2 (current), 28 Nov 2026. Index: Class 6 term 1 EM, Class 8 EM and Class 8 TM
(1410 chunks, 1375 searchable after removing 35 garbled Tamil-medium chunks).

| Mode / model | Set | Retriever | n | recall@3 | recall@5 | MRR |
|---|---|---|---|---|---|---|
| full / e5 | all | BM25 | 828 | 0.889 | 0.932 | 0.808 |
| full / e5 | all | vector | 828 | 0.901 | 0.946 | 0.823 |
| full / e5 | all | **fused** | 828 | **0.929** | **0.955** | **0.851** |
| full / e5 | Class 6 exercise | fused | 157 | 0.949 | 0.987 | 0.882 |
| full / e5 | Class 6 Tanglish | fused | 10 | 0.900 | 0.900 | 0.817 |
| full / e5 | Class 8 exercise | fused | 639 | 0.923 | 0.947 | 0.842 |
| full / e5 | Class 8 Tanglish | fused | 22 | 0.955 | 1.000 | 0.918 |
| full / minilm | all | BM25 | 828 | 0.889 | 0.932 | 0.808 |
| full / minilm | all | vector | 828 | 0.842 | 0.900 | 0.765 |
| full / minilm | all | fused | 828 | 0.896 | 0.938 | 0.830 |
| full / minilm | Class 6 Tanglish | fused | 10 | 0.900 | 1.000 | 0.825 |
| full / minilm | Class 8 Tanglish | fused | 22 | 0.955 | 1.000 | 0.918 |
| packs-only / e5 | Class 8 all | BM25 | 661 | 0.787 | 0.850 | 0.715 |
| packs-only / e5 | Class 8 all | vector | 661 | 0.844 | 0.893 | 0.768 |
| packs-only / e5 | Class 8 all | fused | 661 | 0.849 | 0.880 | 0.779 |
| packs-only / e5 | Class 8 Tanglish | fused | 22 | 0.955 | 0.955 | 0.939 |

(Class 6 packs are not compiled yet, so packs-only covers Class 8 only.)

**Model choice: multilingual-e5-small** (`data/packs/meta.json`). It beats
paraphrase-multilingual-MiniLM-L12-v2 on fused recall@5 (0.955 against 0.938) and on vector-only
recall (0.946 against 0.900). On the 32 Tanglish queries the two tie on fused recall@5 (e5 0.969,
MiniLM 1.0 on Class 6 because of one query). On Tanglish the BM25 side carries most of the load,
because the glossary lexicon maps Tamil words to English terms.

**Latency** (this laptop, CPU): vector query median 6.0 ms (embedding the query plus brute-force
cosine over 1375 float32 vectors), hybrid median 6.1 ms.

## Iteration log

1. **28 Nov, first index** (Class 6 t1 + Class 8 EM, 862 chunks). Fused recall@5 0.953 (e5),
   0.938 (MiniLM); Tanglish 0.969. Lexicon built from every word of every glossary phrase.
2. **Lexicon fix.** Single Tamil words taken out of multi-word glossary terms were mapping too
   broadly ("elai" matched இலைக் கணு = Nodes). A word now maps only to the English words shared
   by all the glossary terms that contain it (இயக்கம் -> motion). The Class 8 Tamil-medium book
   was added, and 35 chunks on its 34 partly garbled pages were taken out of retrieval. Fused
   recall@5 0.955 (e5). Misses are mostly HOTS questions whose gold section is one of two that
   would both answer them, and very short fill-in-the-blank stems.

## Out-of-syllabus gate (calibration)

`scripts/calibrate_confidence.py`: top cosine of in-book queries versus 20 real off-syllabus
questions (cricket, recipes, movies, maths, history). e5 cosines are compressed: in-book p10 is
0.833 and off-syllabus p90 is 0.831, so cosine alone cannot separate them. The retrieval gate uses
coverage (share of the query's content words, Tanglish mapped to English, found in the top chunks)
>= 0.34 and cosine >= 0.80 (full) or 0.76 (packs-only). Result: full index accepts 101/112 in-book
and rejects 10/20 off-syllabus. Packs-only accepts 85/112 and rejects 17/20. So retrieval is a
weak first gate. The LLM's NOT_IN_BOOK reply over the retrieved chunks, plus the grounding guard,
is the real second gate.

## Not measured yet

- Tamil-script queries against the Tamil-medium chunks. No Tamil-medium gold yet: aligning TM
  exercise questions to EM ones by position was wrong in 2 of 8 spot checks, so I dropped it.
- Classes 7, 9 and 10 and the other Class 6 terms (books arriving).
