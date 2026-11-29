# Kalvi Thunai (கல்வி துணை)

A Tamil voice study companion for Tamil Nadu State Board students, Classes 6 to 10. A student
talks to it in Tamil, English or Tanglish (a mix of both). It tells a lesson as a short everyday
story, then flips the roles: the student explains the lesson back. Kalvi Thunai checks which key
ideas they covered, using their own words as evidence, and gently asks about the ones they missed.
Doubts are answered from the student's own textbook, with the printed page number.

Built for the "India Runs on Voice" hackathon.

> **Prototype on Gemini Live for adult evaluation (18+ gate).** A version for children would use
> a child-safe provider (for example Sarvam) with verified parent consent. The hosted prototype
> asks every visitor to confirm they are 18 or older. Gemini is used only behind that
> confirmation, or by the owner on their own computer. It never serves students.

![Picker with the fictional demo family](docs/screenshots/phone-profiles.png)
![Home screen of a fictional demo student](docs/screenshots/laptop-home.png)

More screens are in `docs/screenshots/`: the 18+ gate, progress, history, Study Coach and
reports. They were taken with no keys set (hence the "Key not set" notice) and show the
fictional demo family (Kavya and Arun, sample data).

## Run it

```
docker compose up
```

Open http://localhost:8000. The app starts with **no `.env` and no keys**. Everything that needs
a key shows "Key not set" instead of failing, and the screens, sign-up, the demo family, history
and to-dos still work. `docker-compose.yml` turns on the evaluation prototype
(`KT_EVALUATION=1`: 18+ gate, demo family, banner, no search indexing) and one family per browser
(`KT_DEMO_FAMILIES=1`).

To add keys, copy `.env.example` to `.env` and fill in what you have. Every variable is optional.

### Without Docker

```
pip install -r requirements-dev.txt
cd frontend && npm ci && npm run build && cd ..      # the React app, served at /
uvicorn app.main:create_app --factory --port 8000
pytest                                               # offline suite: no keys, no network calls
```

On the first start outside Docker, the search embedding model (multilingual-e5-small, through
fastembed) is downloaded once into the local cache. The Docker image bakes it in at build time.

## How it works

```
 browser (React, Vite)                     server (FastAPI, Python 3.12, SQLite)
 ─────────────────────                     ─────────────────────────────────────────────
 mic -> local VAD -> 16 kHz PCM ──/ws──>   voice session ── speech to text (provider gate)
 orb, captions, cards   <──────────────    persona + talk ── LLM (provider gate) ── LeakGuard
                                           lesson brain: story -> teach back -> score ideas
                                             -> gap questions -> early-class prerequisite
                                           explanation ladder: book -> everyday example
                                             -> as to a child -> break down; claim check
 REST /api/* (session cookie) <──────────> book retrieval: BM25 + e5 vectors over packs
                                           progress, reports, history (FTS), to-dos, notes
                                           app/provider.py: Gemini only behind the 18+ gate
                                           or the owner's own computer; everyone else Sarvam
 data/topics.json, data/packs/  (key ideas in our own words, page numbers, from the books)
```

- **Book content.** `data/packs/` holds one pack per textbook section: key ideas written in our
  own words (Tamil and English), probe questions, terms, prerequisite links that can reach lower
  classes, printed page numbers and one-sentence evidence quotes. `data/topics.json` is the index.
  The textbook PDFs and their full text are not in the repository.
- **Voice routing.** A spoken command ("progress kaattu", "innum simple-a sollu") is routed by
  LLM function calling over a typed list of app actions, not by phrase lists
  (`app/voice/router.py`).
- **No hallucination by design.** Each science sentence of an explanation carries the claims it
  makes and the source each claim comes from. Code checks each claim against that source text
  (fuzzy match plus term overlap, and every number must appear in the source). A sentence that
  fails is never spoken (`app/explain/`). Questions outside the books are answered from another
  class's book, a few allowlisted sites (Wikipedia first), or plain general knowledge. Those
  answers are labelled on the card as not from the student's book.
- **Safety.** Prompts are built in layers, with student text and book text fenced as data. A
  LeakGuard checks every output, and there are strict security headers and a CSP. Paid AI calls
  have per-student and per-server daily caps. Personal details are stripped from history.
  Distress words lead to the Tele-MANAS helpline (14416).

## What works

| area | status |
| --- | --- |
| Sign-up (typed or spoken), profiles, parent PIN, sign-in by username, a family per browser | works |
| Talk with Thunai by voice or text (provider gate; Sarvam path for students) | works with keys |
| Lesson: story, teach back, scoring with quoted evidence, gap questions, idea map | works with keys |
| Doubts: explanation ladder (4 levels), answer cards, claim check, page citations | works with keys |
| Voice commands over the typed action list | works with keys |
| Progress map, reports (student, parent view, print to PDF from the browser) | works |
| History as chats: titles, unit chips, search (Tamil and English), resume, delete | works |
| To-dos, Study Coach week plan, Notes | works |
| Evaluation prototype: 18+ gate, fictional demo family, banner, noindex | works (`KT_EVALUATION=1`) |

Measured on this build (live Gemini checks, Class 9 Science, on the owner's computer):
- 30 textbook questions routed to the right unit and page: 26 in one full run, 29 of 30 after fixes when two
  runs are combined (so not one clean run).
- 10 of 10 deep questions inside units read a page that carries the key terms and were answered from it;
  3 of 3 off-book questions got a helpful answer.
- A goodbye ends the session in 4 of 4 cases; "this question" is answered from the screen in 2 of 2.
- First audio on the Gemini talk path had a median of about 0.75 s.
- Exercise answer keys (Class 9, English medium): 152 of 234 multiple-choice style questions have a key
  built from three agreeing votes; the others say "let's check this one together".

What does not, or not yet:

- Without keys there is no speech, no AI answers and no lesson scoring. The screens explain why.
- On a fresh clone there is no full book index and no book exercise text (both are built locally
  by the admin from copies of the books). Search uses the packs, and "question 3 of unit 2"
  lookups answer that the exercises are not loaded.
- Reply audio in history is stored as WAV in the Docker image (no Opus encoder there).
- Tamil text drafted by a language model needs proofreading by a Tamil teacher.
- Only Science has book content so far: packs for Class 8 (94 topics), Class 9 (80) and part of Class 6 (13).
  Maths, Social Science, English and Tamil for Classes 6 to 10 are listed as coming soon; their textbooks
  are downloaded but the unit reader for them is not finished, so those subjects answer from general knowledge.
- Exercise answer keys exist only for Class 9 (English medium) so far.

## Environment variables

All are optional. Copy `.env.example` for the full, commented list.

| variable | what |
| --- | --- |
| `SARVAM_API_KEY` | speech to text, text to speech and the LLM for students |
| `GEMINI_API_KEY` | the adult evaluation path and offline pack building only |
| `KT_EVALUATION` | `1`: evaluation prototype (18+ gate, demo family, banner, noindex) |
| `KT_DEMO_FAMILIES` | `1`: each new browser gets its own empty family |
| `KT_VOICE_PROVIDER` | `sarvam` forces the Sarvam path for everyone |
| `DEMO_MODE` | `on`, `off` or `auto` (replays recorded audio when there is no key) |
| `SARVAM_BUDGET_INR` | soft cap on estimated Sarvam spend |
| `KT_DAILY_*`, `KT_DEPLOYMENT_DAILY_*` | daily caps on AI calls, speech seconds and TTS characters |
| `DATA_DIR`, `DB_PATH`, `LOG_DIR`, `PORT` | where things live |
| `KT_TRUST_PROXY` | `1` only behind your own reverse proxy |

Never commit a real `.env`.

## Repository layout

| path | what |
| --- | --- |
| `app/` | FastAPI backend: `auth`, `voice`, `brain` (lesson), `explain`, `book` (packs, retrieval), `progress`, `reports`, `history`, `pages`, `security`, `evaluation` |
| `frontend/` | React app (Vite, TypeScript, Tailwind) |
| `data/` | `topics.json`, `packs/`, fixed phrases and their clips, tips, the distress word list |
| `docs/` | API contracts (`api-*.md`), evaluation notes, the pitch deck (`docs/deck/`), the demo script |
| `tests/` | pytest suite (offline; live tests need `KT_LIVE=1`) |

## Content notice

The packs and topic index are derived from the Tamil Nadu State Board science textbooks for
Classes 6 to 10. They are used for non-commercial educational purposes, and all rights in the
textbooks remain with their owners. See [NOTICE](NOTICE).
