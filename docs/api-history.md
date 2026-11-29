# History and memory API (`app/history/`)

Each student has a history of sessions: `lesson`, `doubt`, `talk` and `revision`. Each session
keeps its turn text (student and Thunai), a one-line summary and up to 3 follow-ups. Only text is
stored, never audio. Phone numbers, emails, links and long numbers are redacted
(`app.security.sanitize.strip_pii`) before anything is written. Everything is deleted with the
profile (foreign-key cascade, including the search index). Sessions older than 12 months are
pruned.

Storage is migration 7 in `app/db.py`: `history_sessions` and `history_turns`, plus
`history_fts`, an FTS5 index with the trigram tokenizer. Trigram search works for Tamil script
and English alike and needs at least 3 letters.

## Who writes history

| source | how |
| --- | --- |
| open conversation (`app/voice/talk.py`) | `TalkMemory`: every reply records the student's words and Thunai's reply. When talking stops, the session is closed with a summary and follow-ups from one cheap text-model call (`max_tokens` 150). If that call fails, the student's first line is used. |
| `POST /api/explain` | one `doubt` session per question: the question and what was spoken. The summary is the question (no extra model call). |
| lessons and revision (`app/brain`) | call `HistoryStore(conn).start_session(pid, "lesson", topic_id=...)`, `add_turn(sid, "student" or "thunai", text)` and `end_session(sid, summarize=llm_summarize)` |

## Memory brief

`HistoryStore.memory_brief(profile_id, weak=[...])` returns at most 900 characters (about 300
tokens). It holds the last 5 summaries with "today", "yesterday" or a date, the open follow-ups
from the last 7 days, and the ideas that need more practice. `app/voice/talk.py` puts it in its
system prompt inside a DATA fence named `memory` (cached for 60 s) and tells the model to use it
for "what did we study" questions and never to say it doesn't remember.

## Recall

The voice router has the action `recall_history` with `{when: today|yesterday|week|any,
about?}`. "naan nethu enna padichen?" becomes `{when: "yesterday"}`. The app then calls
`GET /api/history/recall`, which answers from history in the talk language, for example "நேத்து
நாம படிச்சது: ...". With nothing on that day it names the last session ("Last-ஆ ..."). With no
history at all it greets the first session. It never says "I don't remember".

## HTTP

All routes need the student session (`401` without it) and are scoped to that student. Another
student's session id gets `404`. Writes check the same origin.

| route | answer |
| --- | --- |
| `GET /api/history?kind=&limit=20&offset=0` | `{"sessions": [{id, kind, topic_id, title, started_at, ended_at, summary, followups, turns}]}`, newest first |
| `GET /api/history/search?q=` | `{"results": [{session_id, turn_id, text, kind, started_at, summary}]}` (`turn_id` null when the hit is the summary) |
| `GET /api/history/recall?when=yesterday&about=` | `{"when", "text", "sessions"}` (`text` is ready to speak) |
| `GET /api/history/{id}` | one session with `turns: [{id, role, text, ts}]` |
| `DELETE /api/history/{id}` | `{"deleted": id}` |
| `DELETE /api/history` with `{"confirm": true}` | `{"deleted": n}`. Without `confirm` the answer is `422 confirm_required`. |
| `GET /api/family/history?profile_id=&limit=` | parent view (no titles: an automatic title can be the child's own words) (fresh `kt_parent` cookie, else `403 parent_pin_required`). Children of that parent's family only (`404` otherwise). Summaries and follow-ups only, never turn text. |

Times are Unix seconds.
