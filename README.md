<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/media/hero-dark.svg">
    <img src="docs/media/hero-light.svg" alt="Kalvi Thunai: a voice study friend for Tamil Nadu State Board students, Classes 6 to 10" width="100%">
  </picture>
</p>

<p align="center">
  <a href="https://kalvithunai.duckdns.org"><img alt="Live demo" src="https://img.shields.io/badge/live%20demo-kalvithunai.duckdns.org-2e7d32?style=for-the-badge"></a>
  <img alt="Docker" src="https://img.shields.io/badge/docker-compose%20up-2496ED?style=for-the-badge&logo=docker&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-Python%203.12-009688?style=for-the-badge&logo=fastapi&logoColor=white">
  <img alt="React" src="https://img.shields.io/badge/React%2018-TypeScript-3178C6?style=for-the-badge&logo=react&logoColor=white">
</p>

**Kalvi Thunai** (study companion) is a voice-first study friend for students who have a textbook, a phone and
nobody nearby to ask. Say what you are stuck on, in your own language; it opens your class book, explains it
in small steps with the page, and when you say *"now I'll teach you"*, it listens, works out what you really
understood from your own words, and asks about the one thing you missed.

<!-- demo video link goes here -->

## The problem

State Board students in Classes 6 to 10 often study in the evening, on a shared family phone, with
nobody nearby to explain. They think and ask in Tamil, English or a mix, and a general chatbot doesn't know
which book or page they are on. Tamil Nadu has about **1.25 crore school students in 57,935 schools**
(UDISE+ 2024-25, as tabulated by Prof. Arun C. Mehta, Feb 2026); our estimate puts roughly 50 lakh of them in
Classes 6 to 10 (5 of 12 grades, assuming equal cohorts).

## How Kalvi Thunai solves it, live

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/media/moment-dark.svg">
  <img src="docs/media/moment-light.svg" alt="One study moment: she asks about pressure, her book opens at page 26, it explains more simply, she teaches it back, a test date is added with Undo, and a parent sees the report" width="100%">
</picture>

## Why it works

- **Voice first, in seven languages**: Tamil, Tanglish, English, Hindi, Telugu, Malayalam and Kannada. Typing works too.
- **Your own textbook**: it opens the unit and page before it answers a textbook question.
- **Learning by explaining**: what you say is checked against the book's key points, in your own words.
- **Memory**: earlier talks, history, notes, and revisits on day 3, 7 and 21.
- **By voice or by tap**: to-dos, test dates, notes and the study friend's name; what it adds by itself can be undone.
- **Privacy and safety**: the student's voice recordings are not stored, personal details are stripped from history,
  and words of distress lead to the Tele-MANAS helpline (14416).

## Try it

1. Open **[kalvithunai.duckdns.org](https://kalvithunai.duckdns.org)** and confirm you are 18 or older (see the note below).
2. **Create an account**: name, class, book medium, a password. Under a minute.
3. Tap a topic in **Books**, or the mic, and talk: *"Why does a ship float?"* … then *"naan solli tharen"* and explain it back.

> **A hosted preview for adult evaluators** (18+ confirmation on the first visit), for privacy and safety
> compliance. A version for children will run with verified parent consent. Voice and typed words are processed
> by a third-party speech AI service.

## What it does

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/media/features-dark.svg">
  <img src="docs/media/features-light.svg" alt="Talk in seven languages, answers from your own book with the page, teach it back, exercises with hints, memory of past talks, parent reports" width="100%">
</picture>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/media/stats-dark.svg">
    <img src="docs/media/stats-light.svg" alt="72 textbooks, 5 subjects for Classes 6 to 10, 7 talk languages, 386 science topics with key points, 951 automated tests" width="100%">
  </picture>
</p>

## The books

All five subjects for Classes 6 to 10 are imported. Units found, English medium / Tamil medium
(the English and Tamil language books are shared by both):

| Class | Science | Maths | Social Science | English | Tamil |
| :-: | :-: | :-: | :-: | :-: | :-: |
| **6** | 19 / 20 | 16 / 15 | 25 / 25 | 8 | 8 |
| **7** | 19 / 19 | 17 / 17 | 27 / 26 | 8 | 8 |
| **8** | 23 / 23 | 7 / 7 | 25 / 21 | 7 | 8 |
| **9** | 25 / 25 | 9 / 9 | 30 / 30 | 7 | 7 |
| **10** | 19 / 19 | 8 / 8 | 27 / 27 | 7 | 7 |

The textbook PDFs and their full text are **not** in this repository (see [NOTICE](NOTICE)).

## How it works

```mermaid
flowchart LR
  S([Student]) -- voice / typing --> B[React app]
  B <-- WebSocket + REST --> A[FastAPI server]
  A --> V[Real-time speech AI service<br/>one voice]
  V -- tool calls --> T[Book tools<br/>open · search · exercise · teach]
  T --> K[(Book packs + index<br/>BM25 + e5 vectors)]
  A --> E[Doubt answers<br/>claim-checked cards]
  E --> K
  A --> D[(SQLite<br/>accounts · history · progress)]
```

- **Looked up, not remembered.** The voice opens the unit, section, page or exercise before it answers a textbook
  question. Typed doubts go through a claim check: each science sentence names its source, code checks it
  against that text (every number must appear there), and a sentence that fails is not shown.
- **Teaching back is judged on your words.** The book's key points are compared with what you actually said;
  a point only counts as explained when your own words back it up.
- **No phrase lists.** The model understands requests and calls typed actions (open a topic, add a to-do,
  switch language, "I'm teaching now").

<details>
<summary><b>Run it locally</b></summary>

```
docker compose up
```

Open http://localhost:8000. It starts with **no `.env` and no keys**: sign-up, the book map, to-dos, notes and
history work, and anything that needs a key says so instead of failing. To add keys, copy `.env.example` to
`.env`. Hosting notes: [docs/deploy.md](docs/deploy.md).

Without Docker:

```
pip install -r requirements-dev.txt
cd frontend && npm ci && npm run build && cd ..
uvicorn app.main:create_app --factory --port 8000
pytest            # offline: no keys, no network
```
</details>

<details>
<summary><b>Environment variables</b> (all optional)</summary>

| variable | what |
| --- | --- |
| speech and AI service keys | named in [.env.example](.env.example) |
| `KT_EVALUATION` | `1`: the evaluation build (18+ confirmation, no search indexing) |
| `KT_DEMO_FAMILIES` | `1`: each new browser gets its own family |
| `AUTH_ALLOWED_ORIGINS` | the public address of a hosted copy |
| `KT_DAILY_*`, `KT_DEPLOYMENT_DAILY_*` | daily caps on AI calls, speech seconds and read-aloud characters |
| `KT_TRUST_PROXY` | `1` only behind your own reverse proxy |
| `DATA_DIR`, `DB_PATH`, `LOG_DIR`, `PORT` | where things live |

The full commented list is in [.env.example](.env.example). Never commit a real `.env`.
</details>

<details>
<summary><b>Privacy and safety</b></summary>

- Each account is protected by a password (or a PIN for Classes 6 and 7); a parent PIN guards reports and
  resets a forgotten password. Repeated wrong tries are locked out.
- The student's voice recordings are not stored. Conversation text is kept so the study friend can remember
  it; personal details are stripped from it, and it can be deleted in Settings.
- Student and book text are fenced as data in prompts, every reply passes a leak guard, the page runs under a
  strict Content-Security-Policy, and paid AI calls have daily caps.
- Words of distress are answered with the Tele-MANAS helpline (14416).
</details>

<details>
<summary><b>Tech stack and layout</b></summary>

FastAPI (Python 3.12), SQLite, React 18 + Vite + TypeScript + Tailwind, WebSocket audio, a real-time speech AI service,
fastembed (multilingual-e5-small) for book search, Docker.

| path | what |
| --- | --- |
| `app/` | backend: `auth`, `voice` (talk, tools, teaching), `explain`, `book`, `practice`, `progress`, `reports`, `history`, `pages`, `security`, `evaluation` |
| `frontend/` | React app and browser checks (`frontend/scripts/`) |
| `data/` | book map, packs, fixed spoken lines, tips |
| `docs/` | API notes, deployment, the pitch deck (`docs/deck/`) |
| `tests/` | offline test suite |
</details>

## Honest limits

- Without keys there is no speech and no AI answers.
- Some Tamil-medium Social Science and Class 10 Tamil-medium Science text is garbled by the books' PDF fonts,
  and a few units are missing in some Tamil-medium books. Fractions and roots drawn as graphics in maths books
  are partly lost.
- Exercise answer keys are sure for 152 of 234 Class 9 questions, 194 of 242 Class 8 and only 51 of 240
  Class 10; the others are checked "together".
- Teaching back is scored against key points for Science of Classes 8 and 9 and part of Class 6; elsewhere the
  voice compares your explanation with the book text.
- Tamil text drafted by a language model still needs a Tamil teacher's proofreading.

## Credits and content notice

The packs and book map are derived from the Tamil Nadu State Board textbooks (SCERT Tamil Nadu), used for
non-commercial educational purposes; all rights in the textbooks remain with their owners. See [NOTICE](NOTICE).
Built for the "India Runs on Voice" hackathon.
