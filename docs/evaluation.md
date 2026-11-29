# Evaluation prototype mode (`KT_EVALUATION=1`)

It is off by default in code. `docker-compose.yml` turns it on, together with
`KT_DEMO_FAMILIES=1`, for the hackathon evaluation server. It does not change which voice or AI
provider is used. Code: `app/evaluation/`, `frontend/src/components/Evaluation.tsx`. Tests:
`tests/evaluation/`, `frontend/tests/evaluation.test.tsx`.

| piece | what |
| --- | --- |
| E1 18+ gate | The first screen says "Kalvi Thunai prototype for the India Runs on Voice hackathon. For evaluators and adults only (18+). Not for use by children yet." and has a required "I am 18 or older" tick. `POST /api/evaluation/adult {"confirm": true}` sets an httpOnly `kt_adult` cookie (30 days). Only its SHA-256 and the time are stored (`adult_confirmations`, migration 11), never a birth date. Without it, `POST /api/profiles` (sign-up) and `POST /api/onboarding/parse` (spoken sign-up) answer `403 adult_confirmation_required`, and the voice socket `/ws` closes with code 4403. All of this is enforced on the server. |
| E2 demo family | "Try the demo family" (`POST /api/evaluation/demo-family`, needs the 18+ cookie) makes a fresh per-browser family with two fictional students, Kavya (Class 9) and Arun (Class 6). They get a few days of invented progress on real topics, every history line starts "Sample data", and the profiles carry `sample: true` (picker, `/api/me`, reports). The answer includes the demo family's parent PIN, and the family cookie is set. `POST /api/evaluation/demo-login {"profile_id"}` signs into a sample student of this browser's family with one tap. Real students always need their password. Sign-up wording becomes "Create a test student profile". The parent-consent code is unchanged. |
| E3 banner and /about | A footer banner on every screen: "Prototype for adult evaluation. A production version for children would use a child-safe voice provider with verified parent consent." It links to `/about`. |
| E4 noindex | A `<meta name="robots" content="noindex, nofollow, noarchive">` is put into the served page, every response gets an `X-Robots-Tag` header, and `/robots.txt` disallows everything. With the mode off, `/robots.txt` is a 404 and nothing is added. |

`GET /api/evaluation` returns `{"enabled": false}`, or `{"enabled": true, "adult_confirmed",
"gate", "banner"}`. The other evaluation routes answer 404 when the mode is off. A browser may
create at most 10 demo families an hour.
