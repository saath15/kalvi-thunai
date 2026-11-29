# To-dos, Study Coach and Notes API (proposed)

The frontend builds these pages against the shapes below. Until a route exists the page shows a
clear "coming soon" state, never sample data. History is already documented in
`docs/api-history.md`; reports and progress in `docs/api-reports.md`.

Conventions are those of `docs/api-auth.md`: student session cookie, same-origin check on writes,
errors as `{"error", "message", "message_ta"}`, `401 not_signed_in`, another student's id `404`.
Times are Unix seconds; dates are `YYYY-MM-DD` in Indian time. Text fields are stored as text only
and pass `strip_pii` like history. Titles of topics and ideas come from `data/topics.json` only.

## To-dos

A student's own list: homework, revision, exam dates and their own items.

```json
GET /api/todos?from=2026-11-29&days=7
200 {"today": "2026-11-29",
     "items": [{"id": 12, "kind": "homework" | "revision" | "exam" | "own",
                "title": "Exercise 3, page 42", "topic_id": "c8-1.2" | null,
                "due": "2026-11-30" | null, "time": "18:30" | null,
                "done": false, "done_at": null, "source": "student" | "revisit" | "parent",
                "revisit_id": 4 | null, "created_at": 1764400000}],
     "checkins": [{"date": "2026-11-29", "minutes": 25, "sessions": 2, "ideas_covered": 3}]}
```

- `items` holds everything due in `[from, from + days)` plus undated open items. Due revisits from
  the progress store appear as `kind: "revision"`, `source: "revisit"` (read-only titles).
- `checkins` is one row per day in the window that had any study (from sessions). No row means no
  study that day; the UI never shows invented minutes.

| route | body | answer |
| --- | --- | --- |
| `POST /api/todos` | `{kind, title (1-120), topic_id?, due?, time?, subject?}` | `201` item |
| `PATCH /api/todos/{id}` | any of `{title, due, time, subject, done}` | `200` item |
| `DELETE /api/todos/{id}` | | `{"deleted": id}` |

`kind: "exam"` items are exam dates (`due` required). A revisit item can only be marked done
(`PATCH {done: true}` completes the revisit).

## Study Coach

The next test and a week planner built from the student's weak ideas.

```json
GET /api/coach
200 {"next_test": {"todo_id": 31, "title": "Science unit test", "due": "2026-12-04",
                   "days_left": 5, "topics": ["c8-1.2", "c8-3.1"]} | null,
     "week": [{"date": "2026-11-29",
               "items": [{"kind": "revise" | "practice" | "new",
                          "topic_id": "c8-1.2", "title_en": "...", "title_ta": "...",
                          "idea_id": "c8-1.2-i3" | null, "idea_en": "..." | null,
                          "page": 2, "minutes": 10, "reason": "weak_idea" | "revisit_due" | "test_topic" | "next_in_book"}]}],
     "this_week": {"minutes": 40, "sessions": 3, "ideas_covered": 5, "goal_minutes": 70},
     "note": null}
```

- `next_test` is the nearest open `exam` to-do; `null` when there is none.
- `week` has 7 days from today. Items come from rules over real data: due revisits, ideas under
  0.4 (weakest first), the test's topics, then the next unseen topic in book order. At most 3
  items a day. With no data at all, `week` days are empty and `note` says why.
- `goal_minutes` is the daily time limit set by the parent times 7, or `null`.

## Notes

Saved from answer cards ("Save to notes") and from lessons.

```json
GET /api/notes?q=&limit=50&offset=0
200 {"notes": [{"id": 7, "title": "What is NASA?", "card": { ...AnswerCard JSON... } | null,
                "text": "..." | null, "topic_id": "c8-8.3" | null, "page": 90 | null,
                "source": "doubt" | "lesson" | "own", "history_session_id": 55 | null,
                "created_at": 1764400000}]}
```

| route | body | answer |
| --- | --- | --- |
| `POST /api/notes` | `{title (1-120), card? (AnswerCard JSON, validated server-side), text? (<= 2000), topic_id?, page?, source, history_session_id?}` | `201` note |
| `PATCH /api/notes/{id}` | any of `{title, text}` (a saved answer card stays as it was) | `200` note |
| `DELETE /api/notes/{id}` | | `{"deleted": id}` |
| `DELETE /api/notes` | `{"confirm": true}` | `{"deleted": n}` |

`card` is the same schema the explain API returns (`app/explain/types.py` `AnswerCard`); the UI
renders it as text nodes only.

## Settings fields the pages need

`PATCH /api/me` additions (auth API):

| field | values | default |
| --- | --- | --- |
| `talk_style` | `"friend"`, `"teacher"` | `"friend"` |
| `start_language` | `"auto"`, `"tamil"`, `"english"` | `"auto"` |
| `captions` | `true`, `false` | `true` |
| `text_size` | `"normal"`, `"large"`, `"larger"` | `"normal"` |

Parent controls (parent cookie): `PATCH /api/family/settings {daily_minutes: 15-240 | null,
weekly_report: bool}` -> `200 {daily_minutes, weekly_report}`; `GET /api/family/settings`.

The voice does the same through typed actions (`app/voice/tools.py`) and the page is told at once
(`data.changed`, and `data.added` for the chip with Undo; see `docs/ws-protocol.md`).
