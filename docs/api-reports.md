# Reports, progress and voice command API

Code: `app/reports/` (reports), `app/voice/router.py` and `app/voice/router_api.py` (voice
commands). Curated tip and summary text: `data/tips.json` (Tamil script and English).
Cookies and error shapes are the same as in `docs/api-auth.md`. Use `credentials: "include"`.

Reports are about one student at a time. They never compare or rank children, and the wording
is encouraging ("needs a little more practice", never "failed"). Titles, chapters and printed
pages come only from `data/topics.json` and `data/packs/*.json`. When a topic, idea or
prerequisite is not in them, the raw id is shown and `known` is `false`. Titles are never
invented.

## Periods

`period` is `week` (last 7 days), `month` (last 30 days) or `all` (everything). These are rolling
windows ending now. Anything else gets FastAPI's 422. Times are ISO 8601 in Indian time.
Streak days are counted in Indian time.

## Mastery bands

| band | score | `label.en` | `label.ta` |
| --- | --- | --- | --- |
| `strong` | 0.7 or more | Strong | நன்றாகத் தெரியும் |
| `growing` | 0.4 to under 0.7 | Getting there | நன்றாக வளர்கிறது |
| `needs_practice` | under 0.4 | Needs a little more practice | இன்னும் கொஞ்சம் பயிற்சி தேவை |
| `not_tried` | no score | Not tried yet | இன்னும் முயற்சிக்கவில்லை |

Show `label` as is. Don't colour-code in a way that reads as a failure: use the app's green
scale.

## GET /api/reports/me?period=week

Needs a student session (`401 not_signed_in` without one). It only ever returns the signed-in
student. Any other query parameter is ignored.

```json
{
  "period": "week", "since": "2026-11-21T18:00:00+05:30", "until": "2026-11-28T18:00:00+05:30",
  "profile": {"id": 1, "display_name": "கவின்", "class": 8, "medium": "tamil",
              "talk_language": "tamil", "avatar": "leaf"},
  "minutes": 25.0, "sessions": 3,
  "topics_taught": [{"topic_id": "c8-1.1", "title_en": "...", "title_ta": "...", "class": 8,
                     "chapter": 1, "page": 10, "known": true}],
  "ideas": {"covered": 3, "partly": 1, "missing": 2},
  "weakest": [{"idea_id": "...", "topic_id": "c8-1.1", "idea_en": "...", "idea_ta": "...",
               "topic_title_en": "...", "topic_title_ta": "...", "page": 14, "score": 0.1,
               "last_status": "missing", "band": "needs_practice",
               "label": {"en": "Needs a little more practice", "ta": "..."}, "known": true}],
  "gaps": {"found": 2, "fixed": 1, "items": [
    {"gap_id": 1, "topic_id": "c8-1.1", "idea_id": "...", "idea_en": "...", "idea_ta": "...",
     "topic_title_en": "...",
     "prerequisite": {"id": "c6-...", "title_en": "...", "title_ta": "...", "class": 6,
                      "page": 5, "known": true},
     "found_at": "...", "fixed": false, "fixed_at": null}]},
  "streak_days": 2,
  "due_revisits": [{"topic_id": "c8-1.1", "title_en": "...", "...": "...", "revisit_id": 4,
                    "interval_days": 3, "due_at": "..."}],
  "next_topics": [{"topic_id": "c8-1.1", "title_en": "...", "title_ta": "...", "page": 10,
                   "known": true, "reason": "revisit_due", "interval_days": 3}],
  "tips": [{"id": "gap:1", "kind": "open_gap", "en": "...", "ta": "...",
            "idea_id": "...", "topic_id": "c8-1.1"}]
}
```

- `minutes`, `sessions`, `ideas`, `topics_taught` and the gaps cover the period. `topics_taught`
  counts lesson, revisit and revision sessions only, not doubts.
- `weakest`: up to 5 ideas practised in the period that are not yet strong, lowest first.
- `due_revisits`: the 3, 7 and 21-day revisits that are due now, whatever the period.
- `next_topics`: up to 3. Due revisits come first (`reason: "revisit_due"`), then topics with
  ideas that aren't strong yet (`"practice"`, weakest first, with `idea_id`), then the next
  unseen topic in book order for the student's class and medium (`"new"`).
- `tips`: up to 4, picked by rules from the student's own data. Each one names its idea or
  topic:

| `kind` | when | names |
| --- | --- | --- |
| `open_gap` / `open_gap_noclass` | an early-class gap found in the period and not fixed yet | the idea and the lower-class lesson (with its class when known) |
| `partly_idea` | an idea last explained partly | the idea and its topic |
| `weak_idea` / `weak_idea_nopage` | an idea under 0.4 | the idea and its printed page |
| `due_revisit` | the earliest due revisit | the topic and the interval |
| `start_topic` | none of the above apply | the first recommended topic |

## GET /api/reports/me/summary-text?period=week

```json
{"period": "week", "talk_language": "tamil", "source": "template",
 "text": "கவின், இந்த வாரம் 25 நிமிடம் படித்தீர்கள். ..."}
```

A short spoken summary in the student's talk language (Tamil, Tanglish or English), filled from
the report with the templates in `data/tips.json`. The voice engine speaks it. No LLM polish is
applied. The template text already reads naturally, and a model call would add latency and
cost to a fixed sentence.

## GET /api/progress/me

The mastery map for the Progress screen. It covers every topic the student has scored ideas
in, with every key idea of that topic, tried or not.

```json
{"profile": {...},
 "topics": [{"topic_id": "c8-1.1", "title_en": "...", "title_ta": "...", "class": 8,
             "chapter": 1, "page": 10, "known": true, "strong": 1, "total": 4, "average": 0.36,
             "ideas": [{"idea_id": "...", "idea_en": "...", "idea_ta": "...", "page": 11,
                        "score": 0.5, "last_status": "covered", "attempts": 1,
                        "band": "growing", "label": {"en": "...", "ta": "..."}}]}],
 "bands": {"strong": {...}, "growing": {...}, "needs_practice": {...}, "not_tried": {...}},
 "thresholds": {"strong": 0.7, "needs_practice_below": 0.4}}
```

Untried ideas have `score: null`, `attempts: 0` and `band: "not_tried"`.

## GET /api/family/reports?period=week

Parent view. It needs a fresh `kt_parent` cookie from `POST /api/family/verify-pin`.
Otherwise you get `403 parent_pin_required`, and a student session alone is not enough.

```json
{"period": "week",
 "children": [{"profile": {"id": 1, "display_name": "...", "class": 8, "...": "..."},
               "report": { ...same shape as /api/reports/me... }}]}
```

Each child is a separate block in sign-up order (not ordered by any score). One child's data
never appears in another child's block. There are no ranking, comparison or family-total
fields. Show each block on its own.

## GET /report/print?period=week

A print-friendly HTML page of the signed-in student's report. It's bilingual (English with
Tamil under it), on an A4 `@page`, in the app's light green and white style. The font stack is
Tamil-capable: Noto Sans Tamil from Google Fonts when online, then Nirmala UI, Latha and Tamil
Sangam MN. A "Save as PDF / Print" button calls `window.print()`. The button and any navigation
are hidden in print. Without a session it returns `401` with a short HTML sign-in note.
Everything is HTML-escaped.

**Download PDF is the browser's own Save as PDF.** This is deliberate. Server-side PDF
libraries such as WeasyPrint need system libraries (Pango, Cairo) and installed Tamil fonts. We
can't verify those on the development machine, and they don't install on aarch64 Linux
without apt packages. The student's browser already has Tamil fonts and shapes the text
correctly. The frontend's "Download PDF" button should open `/report/print?period=...` in a new
tab (or an iframe) and call `print()`.

## POST /api/voice/command

Turns one transcript into one typed app command. It needs a student session. Cross-site
`Origin` gets `403 bad_origin`.

```json
{"transcript": "intha maasam report kaattu", "context": {"screen": "learn"}}
```

`context` is optional. The server always replaces `context.profile` with the signed-in student
(name, class, medium, talk language). When the client sends no `topics`, the server adds the
topic titles for the student's class from `data/topics.json`. It also adds the other family
profile names for `switch_profile`. The client may send `screens` (the screen names valid
right now, a subset of the list below) and `topics` (`[{id, title_en, title_ta}]`).

```json
200 {"action": "show_report", "args": {"period": "month"}, "confidence": 0.93,
     "needs_confirmation": false, "readback": "இந்த மாத report காட்டுறேன்.", "say": "",
     "refused": null}
```

| `action` | `args` |
| --- | --- |
| `navigate` | `{"screen": "learn" \| "doubt" \| "revise" \| "progress" \| "reports" \| "settings" \| "library"}` |
| `start_lesson` | `{"topic": "<title or words said>", "topic_id": "<id when it matched a context topic exactly, else null>"}` |
| `ask_doubt` | `{"text": "..."}` |
| `revise` | `{"chapter": 3 \| "<name>" \| null}` |
| `show_report` | `{"period": "week" \| "month" \| "all"}` |
| `switch_profile` | `{"name": "<name>" \| null}` (null means log out to the profile picker) |
| `change_setting` | `{"field": "name" \| "class" \| "school" \| "medium" \| "talk_language" \| "voice_speed", "value": ...}` (class 6 to 10, medium tamil/english, talk_language tamil/tanglish/english, voice_speed 0.5 to 2.0) |
| `repeat`, `slower`, `stop`, `help`, `none` | `{}` |

- `needs_confirmation` is set by the server, never by the model. It's true for
  `switch_profile` (including log out) and for `change_setting` of `name` or `class`. Speak
  `readback` (in the talk language) and act only after a yes. Apply changes with the existing
  `PATCH /api/me`.
- `confidence` (0 to 1) is the model's own estimate. The app may ask before acting on a low
  one.
- `action: "none"` comes with `say`, a fixed spoken line in the talk language: not understood,
  or voice commands unavailable (no key, provider down).
- **Passwords and PINs are typed only.** If the words try to say, set or change a password or
  PIN, the answer is `action: "none"`, `refused: "secret"` and a fixed `say` asking the student
  to type it. Whatever the model wrote is dropped, so a spoken secret is never echoed back,
  and no action can set one. Deleting a profile is not a voice action either: it stays behind
  the parent PIN in Settings.
- How it works: LLM function calling over the typed action enum (no regex, no phrase lists).
  The function list goes in the prompt (the shared client has no native tools parameter), and
  JSON mode plus pydantic check the call. A reply that doesn't validate gets one retry, then
  `none`. Transcripts are not logged.

From Python (the WebSocket session): `from app.voice.router import route;
route(transcript, context) -> Command`. It's sync, so run it in a thread from async code. It
never raises.

### Provider and latency

Measured with `KT_LIVE=1 python scripts/router_latency.py` on 28 Nov 2026, over 20 utterances
written as a student would say them (Tamil, Tanglish, English, every action, plus a spoken
password):

| provider | correct | p50 | p95 |
| --- | --- | --- | --- |
| sarvam-105b-conversations, reasoning off | 18/20, then 20/20 after sharper function descriptions | 1.3 to 1.6 s | 1.6 to 1.8 s |
| Gemini flash (3.x) | not measurable: 429 quota exhausted / 503 high demand on every flash model | | |

Sarvam is the default (`DEFAULT_PROVIDER` in `app/voice/router.py`, override with
`KT_ROUTER_PROVIDER=gemini`). The free Gemini tier allows about 20 requests per model per day,
which can't carry a call on every utterance. The two measurement runs cost 0.34 rupees of
Sarvam, logged in `logs/usage.jsonl`. Router replies skip the shared LLM disk cache, so a
reply to a spoken secret is never written anywhere.
