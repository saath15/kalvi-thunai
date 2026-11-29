# To-dos, Study Coach and Notes: server notes

The shapes are the ones in `docs/api-pages.md` (used by the frontend). This file lists
only what the server adds or decides. Code: `app/pages/` (migration 9). Tests:
`tests/pages/test_pages.py`.

- **Revisit to-dos** have a negative `id` (`-revisit_id`). `PATCH /api/todos/{id}` with
  `{"done": true}` completes the revisit in the progress store. Any other change, or
  `done: false`, gets `422`. Overdue revisits are listed with today as `due`. They also carry
  `title_en`, and `title` is the Tamil topic title when there is one.
- **Validation.** Dates must be real `YYYY-MM-DD` dates and times `HH:MM`, otherwise `422
  invalid`. An `exam` needs `due`. Titles and text pass `strip_pii` (phone numbers become
  `[phone]`).
- **Notes.** A note needs a `card` or `text`. `card` is validated against `AnswerCard`
  (`app/explain/types.py`), and an invalid card gets `422`. `history_session_id` is kept only
  when it is the student's own history session, otherwise it is stored as `null`. `q` searches
  the title, text and card text.
- **Coach.** Items are placed in rule order: due revisits (on their due day), the test's topics
  (before the test), ideas under 0.4 (weakest first), then the next unseen topic for the
  student's class and medium in book order. There are at most 3 items a day and each is 10
  minutes. `this_week` counts from Monday (Indian time). `goal_minutes` is the parent's
  `daily_minutes` x 7.
- **Settings.** `PATCH /api/me` accepts `talk_style`, `start_language`, `captions` and
  `text_size`, and `/api/me` returns them. `GET` and `PATCH /api/family/settings` need a fresh
  parent cookie and act on that parent's family.
- **Voice tools.** `app.pages.store.add_todo(conn, profile_id, kind=..., title=..., due=...)`,
  `tick_todo(conn, profile_id, todo_id)` and `list_todos(conn, profile_id, catalog, days=7)` are
  plain functions for talk mode. They raise `PagesError` (with `.code` `invalid` or
  `not_found`) on bad input.
