# Evaluation prototype mode (`KT_EVALUATION=1`)

It is off by default in code. `docker-compose.yml` turns it on, together with
`KT_DEMO_FAMILIES=1`, for the hackathon evaluation server. Visitors who pass the 18+ check get the Gemini voice and AI
when a Gemini key is set (`app/provider.py`). Code: `app/evaluation/`, `frontend/src/components/Evaluation.tsx`. Tests:
`tests/evaluation/`, `frontend/tests/evaluation.test.tsx`.

| piece | what |
| --- | --- |
| E1 18+ gate | The first screen says "Kalvi Thunai prototype for the India Runs on Voice hackathon. For evaluators and adults only (18+). Not for use by children yet." and has a required "I am 18 or older" tick. `POST /api/evaluation/adult {"confirm": true}` sets an httpOnly `kt_adult` cookie (30 days). Only its SHA-256 and the time are stored (`adult_confirmations`, migration 11), never a birth date. Without it, `POST /api/profiles` (sign-up) and `POST /api/onboarding/parse` (spoken sign-up) answer `403 adult_confirmation_required`, and the voice socket `/ws` closes with code 4403. All of this is enforced on the server. |
| E2 real accounts | No demo family or sample data: every visitor makes a real account (name, class, medium, username, password or PIN, parent consent). Each browser has its own family (`KT_DEMO_FAMILIES=1`); accounts are kept, only empty families are cleaned up. |
| E3 /about | The first screen links to `/about`, which explains the prototype and the 18+ check. There is no strip across the app's pages. |
| E4 noindex | A `<meta name="robots" content="noindex, nofollow, noarchive">` is put into the served page, every response gets an `X-Robots-Tag` header, and `/robots.txt` disallows everything. With the mode off, `/robots.txt` is a 404 and nothing is added. |

`GET /api/evaluation` returns `{"enabled": false}`, or `{"enabled": true, "adult_confirmed",
"gate", "banner"}`. The other evaluation routes answer 404 when the mode is off. A browser may
create at most 10 demo families an hour.
