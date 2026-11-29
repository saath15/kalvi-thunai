# Sessions API (history as chats)

Each student's conversations with Thunai (talk, lessons, doubts, revision) are stored as
**sessions**, like chats. The routes below are for the Sessions screens. The older
`/api/history` routes (`docs/api-history.md`) keep working on the same data.

All routes need the student session cookie and only ever touch the signed-in student's own
sessions: another student's id gets `404 not_found`. Writes need the same origin. Times are
Unix seconds and dates `YYYY-MM-DD` (Indian time). Text is stored with phone numbers, emails and
links redacted. The child's own voice is never stored. Thunai's spoken replies are kept as audio
for 30 days.

## Session object (list item)

```json
{"id": 42, "title": "Acid rain and its causes", "kind": "talk",
 "subject": "science", "units": [{"unit_no": 11, "title": "Air"}],
 "pinned": false, "started_at": 1764400000, "last_activity": 1764401200, "ended_at": 1764401300,
 "live": false, "turns": 14, "duration_s": 1300,
 "summary": "Asked why rain turns acidic and how it harms buildings.",
 "followups": ["Revise the difference between nitric and sulphuric acid"]}
```

- `title` is 3 to 5 words. It is generated when the session ends, by the same cheap summary call
  that makes `summary` and `followups`. When the model is unavailable, the title is the student's
  first line (first 5 words). A title the student renamed is never overwritten.
- `kind`: `talk`, `lesson`, `doubt` or `revision`. `subject` is `"science"` for now.
- `units` are chips built from the book pages the session used, in the order first used.
- `live`: true while the session is still running (no `ended_at` yet).
- A new session starts after 30 minutes without a turn, or when the student asks for one
  (`POST /api/sessions/new`).

## GET /api/sessions

Query: `query` (full-text search, any script, 3+ letters), `subject`, `from` (sessions that
started on or after that date), `cursor` (from the previous page), `limit` (1-50, default 20).

```json
200 {"pinned": [ ...session objects, only on the first page (no cursor)... ],
     "sessions": [ ...newest first, pinned ones excluded... ],
     "next_cursor": "1764400000.0:42" | null}
```

## GET /api/sessions/{id}

The session object above plus `turns` and `ideas_learned`:

```json
{ ...session object...,
  "turns": [
    {"id": 901, "role": "student", "text": "acid rain eppadi varudhu?", "ts": 1764400010,
     "via": "voice" | "typed", "card": null, "book": [], "audio": null},
    {"id": 902, "role": "thunai", "text": "Factory smoke mixes with rain...", "ts": 1764400013,
     "via": "voice", "card": { ...AnswerCard JSON or null... },
     "book": [{"topic_id": "c8-11.5", "unit_no": 11, "page": 120}],
     "audio": {"url": "/api/sessions/turns/902/audio", "mime": "audio/ogg" | "audio/wav",
               "duration_ms": 4200, "expires_at": 1767000000} | null}
  ],
  "ideas_learned": [{"topic_id": "c8-11.5", "idea_id": "c8-11.5-i1",
                     "idea_en": "...", "idea_ta": "...", "status": "covered"}]}
```

- `via` is `"typed"` for text the student typed and `"voice"` for speech. Thunai's turns are
  `"voice"` when they were spoken.
- `ideas_learned`: the key ideas the student explained during this session (`covered` or
  `partly`, from the progress store), with real titles from the book.

## GET /api/sessions/{id}/turns?since={turn_id}

Live updates for a running session (poll every 2-3 s while `live` is true). It returns the turns
after `since` (`0` for all) and the session's current state:

```json
200 {"turns": [ ...turn objects... ], "live": true, "title": "...", "last_activity": 1764401200}
```

## GET /api/sessions/turns/{turn_id}/audio

Thunai's spoken reply for that turn: `audio/ogg` (Opus) when the server has an encoder, else
`audio/wav` (mono 16-bit, at most 1 MB). The answer is `404` when there is no audio, it is older
than 30 days, or it is another student's. Use the `url` from the turn object.

## PATCH /api/sessions/{id}

`{"title"?: "1-60 characters", "pinned"?: true|false}` returns the session object.

## DELETE /api/sessions/{id}

`{"deleted": 42}`. The turns and their audio go with it.

## POST /api/sessions/{id}/resume

`{"ok": true, "session_id": 42}`. The next talk connection of this student continues that session
instead of starting a new one. The voice code reads the recent turns and the open book page
through `app.history.sessions.resume_context(conn, profile_id)`.

## POST /api/sessions/new

`{"ok": true}`. The next talk connection starts a new session, even within 30 minutes.

## For the voice code (Python)

```python
from app.history.sessions import resume_context, save_reply_audio

ctx = resume_context(conn, profile_id)
# {"mode": "resume", "session_id": 42, "turns": [{"role", "text"}...last 8], "book_node": {...} | None}
# or {"mode": "new"} / {"mode": "auto"} (continue a session active in the last 30 min, else new)

turn_id = memory.note(student_text, reply, meta, via="voice")   # TalkMemory.note returns Thunai's turn id
save_reply_audio(conn, turn_id, pcm_bytes, sample_rate)          # 16-bit mono PCM; never the child's voice
```
