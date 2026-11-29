# Family profiles, sign-in and admin API

One family shares one device. Each child gets a profile with their own login. A parent PIN
guards consent, deletion and (later) reports and settings. Textbooks are managed by a separate
admin identity that only the owner has.

All bodies are JSON. All paths start with `/api`. Code: `app/auth/`, database: `app/db.py`.

## Conventions

**Cookies** (set by the server, all `HttpOnly`, `Secure` when the request is HTTPS, including
behind a proxy that sends `X-Forwarded-Proto: https`):

| Cookie | What | Path | SameSite | Lifetime |
| --- | --- | --- | --- | --- |
| `kt_session` | student session | `/` | Lax | 30 days, sliding (renewed at most hourly while used) |
| `kt_parent` | parent verified | `/` | Strict | 10 minutes |
| `kt_admin` | admin session | `/api/admin` | Lax | 12 hours |

The frontend never reads these. Use `fetch(url, {credentials: "include"})` (or same-origin).
Student and admin sessions live in different tables: a student cookie never works on
`/api/admin/*` and an admin cookie never works on student routes.

**Origin check.** Every `POST`, `PATCH` and `DELETE` with an `Origin` header that is not the
app's own origin is rejected with `403 {"error": "bad_origin"}`, as is any request with
`Sec-Fetch-Site: cross-site`. Extra allowed origins come from `AUTH_ALLOWED_ORIGINS`
(comma separated). When the variable is unset, the Vite dev server origins
`http://localhost:5173` and `http://127.0.0.1:5173` are allowed.

**Errors.** Every error from these routes has the same top-level shape:

```json
{"error": "wrong_secret", "message": "That password or PIN is not right.",
 "message_ta": "கடவுச்சொல் அல்லது PIN தவறு.", "attempts_left": 3}
```

`error` is a stable code to switch on; `message` (English) and `message_ta` (Tamil, most errors)
can be shown as is. Validation errors are `422 {"error": "invalid", "message", "fields":
[{"loc": ["secret"], "msg": "...", "type": "..."}]}`. Error bodies never contain the submitted
password, PIN or any hash. The only exception to the shape is `GET /api/username-suggest`
with a missing `name`, which gets FastAPI's default 422.

**Lockouts.** Wrong secrets are counted per profile (or username), per client IP, for the parent
PIN, and per admin. A profile, the parent PIN or an admin locks after 5 wrong tries; an IP after
20. The first lock lasts 30 s and each further wrong try while the count is high doubles it
(60 s, 120 s, ... up to 1 hour). A correct secret clears the count; counts are forgotten an hour
after the last failure. While locked, even the right secret gets:

```
HTTP 429   Retry-After: 30
{"error": "locked", "message": "Too many wrong tries. Try again in 30 seconds.",
 "message_ta": "...", "retry_after": 30}
```

**Field values.**

| Field | Values |
| --- | --- |
| `class` | integer 6 to 10 |
| `board` | `"TN_STATE_BOARD"` only. `"CBSE"` gives `422 {"error": "board_coming_soon"}` |
| `medium` | `"tamil"` or `"english"` (language of the textbooks) |
| `talk_language` | `"tamil"`, `"tanglish"` or `"english"` (how the child talks to the app) |
| `avatar` | id string, 1 to 32 of `a-z 0-9 _ -` (for example `"leaf"`) |
| `voice_speed` | number 0.5 to 2.0, default 1.0 |
| `display_name` | 1 to 40 characters, any script; spaces and newlines are collapsed |
| `school` | 1 to 120 characters |
| `username` | 3 to 20 of `a-z 0-9 _ .`, starting with a letter or digit; unique ignoring case; stored lower case |
| `credential_type` | `"pin"` (exactly 4 digits, Class 6 and 7 only) or `"password"` (6 to 128 characters) |
| parent PIN | exactly 4 digits |

**Profile object** (`/api/me` shape, returned by sign-up, login, PATCH and credential change):

```json
{"id": 1, "display_name": "கவின்", "username": "kavin", "avatar": "leaf", "class": 6,
 "school": "Govt High School, Madurai", "board": "TN_STATE_BOARD", "medium": "tamil",
 "talk_language": "tamil", "voice_speed": 1.0, "credential_type": "pin", "pin_allowed": true,
 "parent_consent": true, "consent_at": "2026-11-28T10:15:00+00:00",
 "created_at": "2026-11-28T10:15:00+00:00", "updated_at": "2026-11-28T10:15:00+00:00"}
```

`pin_allowed` is false from Class 8. A child promoted to Class 8 with a PIN keeps it working;
the settings screen can suggest switching to a password.

## Public (no session)

### GET /api/profiles

The "Who's studying?" picker.

```json
200 {"profiles": [{"id": 1, "display_name": "கவின்", "avatar": "leaf", "class": 6,
                   "credential_type": "pin"}],
     "family_has_parent_pin": true}
```

### GET /api/family

```json
200 {"has_parent_pin": false, "profile_count": 0}
```

`has_parent_pin: false` means first launch.

### GET /api/username-suggest?name=கவின்

Up to 5 usernames that are free right now. Tamil script is transliterated to Latin
(`கவின்` -> `kavin`); clashes get a number (`kavin1`).

```json
200 {"suggestions": ["kavin1", "kavin2", "kavin3", "kavin4", "kavin5"]}
```

## Sign-up and login

### POST /api/profiles (sign-up)

```json
{"display_name": "கவின்", "class": 6, "school": "Govt High School, Madurai",
 "board": "TN_STATE_BOARD", "medium": "tamil", "talk_language": "tamil", "avatar": "leaf",
 "username": "kavin", "credential_type": "pin", "secret": "4826",
 "parent_pin": "9051", "parent_consent": true, "voice_speed": 1.0}
```

`voice_speed` is optional. `parent_pin`:
- no family PIN yet (first child): required, and it becomes the family's parent PIN;
- family PIN exists: must match it. It may be left out if a fresh `kt_parent` cookie is present.

| Status | Body |
| --- | --- |
| 201 | profile object; `kt_session` cookie set (the new child is signed in) |
| 403 | `wrong_parent_pin` (counts toward the parent PIN lockout), `parent_pin_required` |
| 409 | `{"error": "username_taken", "suggestions": [...]}` |
| 422 | `invalid` (with `fields`), `board_coming_soon`, `consent_required` (`parent_consent` must be `true`) |
| 429 | `locked` (parent PIN) |

Consent is stored as `parent_consent = 1` with `consent_at`. Voice is kept only as text
transcripts elsewhere in the product; nothing here stores audio.

### POST /api/login

```json
{"profile_id": 1, "secret": "4826"}      or      {"username": "kavin", "secret": "4826"}
```

| Status | Body |
| --- | --- |
| 200 | profile object; new `kt_session` cookie (any previous session cookie is replaced) |
| 401 | `{"error": "wrong_secret", "attempts_left": n}` (unknown user gets the same answer) |
| 422 | `invalid` (neither `profile_id` nor `username`) |
| 429 | `locked` with `Retry-After` |

### POST /api/logout

No body. Ends the student session and any parent token. `200 {"ok": true}`.

## Signed-in student (`kt_session`)

All return `401 {"error": "not_signed_in"}` without a live session.

### GET /api/me

`200` profile object.

### PATCH /api/me

Any subset of `display_name`, `class` (promotion), `school`, `medium`, `talk_language`,
`voice_speed`, `avatar`. Other fields are ignored. `null` is rejected.
`200` updated profile object, or `422 invalid`.

### POST /api/me/credential

```json
{"current_secret": "4826", "credential_type": "password", "secret": "new-pass-99"}
```

| Status | Body |
| --- | --- |
| 200 | profile object. Other sessions of this child are signed out; this one stays. |
| 401 | `wrong_secret` (counts toward the lockout) |
| 422 | `invalid` (new secret breaks the rules, for example a PIN from Class 8) |
| 429 | `locked` |

## Parent

### POST /api/family/parent-pin

Change only: `{"pin": "1357", "current_pin": "9051"}`. The first parent PIN is set by the first
sign-up (`parent_pin` in `POST /api/profiles`); before that this route answers 403 `sign_up_first`.

| Status | Body |
| --- | --- |
| 200 | `{"ok": true, "has_parent_pin": true}` |
| 403 | `wrong_parent_pin`, or `sign_up_first` when no family exists yet |
| 409 | `parent_pin_exists` (a PIN exists and `current_pin` was not sent) |
| 422 | `invalid` |
| 429 | `locked` |

### POST /api/family/verify-pin

`{"pin": "9051"}` -> `200 {"ok": true, "expires_in": 600}` and a `kt_parent` cookie that guards
parent-only screens (reports and settings, later). `403 wrong_parent_pin`, `404 no_parent_pin`,
`429 locked`. Other routers protect parent screens with
`Depends(app.auth.context.require_parent)`, which answers `403 parent_pin_required`.

### GET /api/family/audit?limit=50

Parent-only. Send a fresh `kt_parent` cookie, or the PIN in an `X-Parent-Pin` header (that check
counts toward the parent PIN lockout and is itself logged). A student session alone gets
`403 parent_pin_required`; a wrong header PIN gets `403 wrong_parent_pin`; `429 locked`.
`limit` is 1 to 200 (default 50; larger gives 422).

```json
200 {"events": [
  {"ts": "2026-11-28T10:16:40+00:00", "first_ts": "2026-11-28T10:16:02+00:00",
   "kind": "parent_pin_failed", "subject": null, "ip_hash": "3fa9c01e", "count": 4,
   "profile_id": 2},
  {"ts": "2026-11-28T09:02:11+00:00", "first_ts": "2026-11-28T09:02:11+00:00",
   "kind": "admin_login_failed", "subject": "owner", "ip_hash": "b71d0e42", "count": 1,
   "profile_id": null}
]}
```

Newest first, by `ts` (the latest occurrence). A run of identical events (same kind, subject,
ip_hash and profile) less than a minute apart is one row: `count` says how many, `first_ts` when
the run began.

| `kind` | When |
| --- | --- |
| `parent_pin_failed` | wrong parent PIN anywhere (verify-pin, delete, second sign-up, PIN change, this header) |
| `parent_pin_locked` | the wrong try that started a lockout, and every try while locked |
| `parent_pin_ok` | a correct parent PIN |
| `admin_login_failed` / `admin_login_locked` / `admin_login_ok` | the same for `POST /api/admin/login` |

`subject` is the admin username tried (null for parent PIN events). `profile_id` is the
student whose session was attached to the request, or null. `ip_hash` is the first 8 hex digits
of HMAC-SHA256 under a random per-install salt kept in the database, never the IP. The attempted
PIN or password is never stored, not even partly. Only the newest 500 rows are kept.

### DELETE /api/profiles/{id}

Body `{"confirm": true, "parent_pin": "9051"}`. `parent_pin` may be left out when a fresh
`kt_parent` cookie is present.

| Status | Body |
| --- | --- |
| 200 | `{"deleted": 3}` (its sessions go too; if it was the signed-in child, `kt_session` is cleared) |
| 403 | `parent_pin_required`, `wrong_parent_pin` |
| 404 | `not_found` |
| 422 | `confirm_required` |
| 429 | `locked` |

## Spoken onboarding

### POST /api/onboarding/parse

Turns a spoken answer (the STT transcript) into one typed field. The LLM does the routing by
function calling over a typed schema per step; the server then validates the value.

```json
{"step": "class", "transcript": "நான் ஒன்பதாம் வகுப்பு", "context": {}}
```

| `step` | `value` type |
| --- | --- |
| `name` | string (script kept as said) |
| `class` | integer 6 to 10 |
| `school` | string |
| `board` | `"TN_STATE_BOARD"`, `"CBSE"` or `"OTHER"` (sign-up still accepts only TN_STATE_BOARD) |
| `medium` | `"tamil"` or `"english"` |
| `talk_language` | `"tamil"`, `"tanglish"` or `"english"` |
| `yes_no` | boolean (for read-back confirmations; put what was read back in `context`) |
| `username` | username string; pass `{"options": ["kavin1", "kavin2"]}` in `context` so "the second one" works |

`context` is free JSON passed to the model (for example the question asked, or the value being
confirmed).

| Status | Body |
| --- | --- |
| 200 | `{"step": "class", "value": 9, "readback_ta": "நீங்கள் 9-ஆம் வகுப்பு, சரியா?", "confidence": 0.93, "needs_retry": false}` |
| 200 | not understood: `{"value": null, "readback_ta": "<ask again>", "confidence": 0, "needs_retry": true}` |
| 400 | `typed_only` for steps `password`, `pin`, `parent_pin` (or any step naming a password or PIN). Passwords and PINs are always typed; the transcript is not sent anywhere. |
| 422 | `invalid` (unknown step, empty transcript) |
| 503 | `{"error": "key not set", "message": ...}` with no LLM key; `{"error": "llm_unavailable"}` when the providers fail. Typed input keeps working everywhere. |

## Admin (`kt_admin`)

Admins are created only on the server: `python -m app.auth create-admin --username owner`
(password from a hidden prompt, or the first line of stdin with `--password-stdin`; never from
the command line). Also `set-admin-password --username owner` (signs that admin out
everywhere) and `list-admins`. No endpoint can create an admin.

### POST /api/admin/login

`{"username": "owner", "password": "..."}` -> `200 {"id": 1, "username": "owner", "role":
"admin", "created_at": "..."}` and a `kt_admin` cookie (Path `/api/admin`).
`401 {"error": "wrong_secret", "attempts_left": n}`, `429 locked`.

### POST /api/admin/logout

`200 {"ok": true}`.

### GET /api/admin/me

`200` admin object, or `401 {"error": "admin_not_signed_in"}` (also for a student session).

### GET /api/admin/books

```json
200 {"books": [{"id": "...", "title": "...", "class": 9, "subject": "science",
                "medium": "tamil", "status": "ingested", "pages": 212, "sections": 48,
                "chunks": 900, "eval_score": 0.81, "updated_at": "..."}],
     "count": 1}
```

Book fields come straight from the book pipeline's helper (`app.book.admin.list_books`), so
treat every field except `id` as optional. Until that helper exists the answer is
`{"books": [], "count": 0, "note": "book admin helpers are not available yet (app.book.admin)"}`.

### POST /api/admin/reindex

`{"book_id": "..."}` (optional; omit for all books) -> `200 {"ok": true, ...helper result}`.
`501 {"error": "not_available"}` until the book helper exists; `500 {"error":
"reindex_failed"}` if it raises.

## For other routers

```python
from app.auth.context import get_current_profile, profile_prompt_context, require_parent

@router.get("/api/lesson")
def lesson(profile = Depends(get_current_profile)):
    system = BASE_PROMPT + "\n\n" + profile_prompt_context(profile)
```

`profile_prompt_context` takes a `Profile` or a dict shaped like `/api/me` and returns a short
block with the name, class, medium and talk language. `get_current_admin` guards admin-only
routes.

## Storage

SQLite at `DB_PATH`, default `<DATA_DIR>/state/app.db` (`data/state/` is git-ignored, kept out
of the Docker image, and mounted as a volume by `docker-compose.yml`). Migrations in
`app/db.py` run at startup. Secrets are stored only as scrypt hashes (n=2^14, r=8, p=1, 16-byte
salt); session, parent and admin tokens only as SHA-256. Client IPs are never stored: the
rate-limit table keys them by a salted HMAC and the audit log keeps only 8 hex digits of it.

## Which family a browser sees (`kt_family`)

Sign-up and login set an httpOnly `kt_family` cookie: 7 days, `SameSite=Lax`, and `Secure` on
HTTPS. Only its SHA-256 is stored, in `family_cookies` (migration 10).
`GET /api/profiles` and `GET /api/family` list only that family's profiles. A browser with no
family cookie and no session gets `{"profiles": [], "family_has_parent_pin": <a PIN exists>}`.
To see the picker on such a browser, sign in once with a username. Logout keeps the family
cookie, so the device stays the family's.

**Demo families** (`KT_DEMO_FAMILIES=1`, for a public demo server):

- The first visit with no family cookie creates a new, empty family and sets its cookie.
  `family_has_parent_pin` is false until that family's first sign-up sets the PIN.
- Parent PIN checks, parent tokens, deletes, family reports and history act only on the cookie's
  family. Another family's child id gets `404`.
- New families are capped at 50 per address (keyed by a salted HMAC, never the address) and
  500 in total per day. Past the cap the answer is `429 {"error": "too_many_families"}`.
- Demo families unused for 7 days are deleted with all their profiles and data.

Admin sign-in stays global. Usernames stay unique across all families.
