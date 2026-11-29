# Scoring latency (teach-back scoring prompt, real Class 8 pack)

Script: `KT_LIVE=1 python scripts/scoring_latency.py` (cached transcripts in
`data/cache/brain_scoring/`, results in `data/cache/brain_scoring/latest.json`). Run on 28 Nov 2026.

**Setup.** Topic c8-19.6 Muscles (6 key ideas, page 227). I rendered 9 real sentences with
Sarvam TTS (bulbul:v4-flash, 16 kHz) and transcribed them with the live Sarvam STT (saaras:v4,
codemix, fast, keyterms = topic terms): the six ideas' English lines, idea 1's Tamil line, one
line from another topic (c8-14.4 Indicators) and "எனக்குத் தெரியல". From those I built 10
explanations: full, full with Tamil, first half, second half, one idea, one Tamil idea, nothing,
off-topic, off-topic plus one idea, two scattered ideas. Each model scored all 10 twice, uncached,
with the lesson's real scoring prompt (only this topic's ideas, evidence-quote check). Time is
to the complete JSON reply. Accuracy is against the construction labels (partly = half).

| model | calls | p50 | p95 | accuracy | note |
| --- | --- | --- | --- | --- | --- |
| sarvam-105b-conversations | 20 | **1.37 s** | **1.51 s** | 0.992 | one extra "partly" on a never-said idea (two_scattered) |
| sarvam-105b, reasoning off | 20 | 2.02 s | 2.31 s | 1.000 | |
| Gemini flash (free tier rotation, ended on gemini-3.5-flash-lite) | 20 | 1.49 s | 20.65 s | 1.000 | p95 is quota retries and back-off |

Per-idea status agreement: 105b vs conversations 0.983, 105b vs Gemini 1.000,
conversations vs Gemini 0.983 (60 idea judgements each).

**Default.** `sarvam:sarvam-105b-conversations` (app/brain/understand.py `DEFAULT_SCORE_MODEL`,
override with `KT_SCORE_MODEL`). It is about 0.65 s faster at p50 and 0.8 s at p95. Accuracy
differs by one "partly" in 60 judgements, and a "partly" still gets probed in the gap loop, so
I count it as equal. With the 1 s filler this keeps the result inside the 4 s target with room
for the STT final.

**Spend.** This run added 3.895 rupees to the meter (main checkout `logs/usage.jsonl`). Most of
that was TTS for the 9 clips; the 40 Sarvam scoring calls cost well under a rupee. Gemini is
logged at 0.
