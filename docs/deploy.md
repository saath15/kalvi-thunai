# Deploying the evaluation build

The hosted build is the adult evaluation prototype: Gemini Live behind the 18+ confirmation, a
real accounts kept on the state volume, noindex. It is not for children (see README).

## What is in the image and what is not

In git and in the image: `app/`, `static/`, the built frontend, `data/packs/`, `data/topics.json`,
`data/booktree.json`, `data/clips/`, `data/phrases.json`, `data/distress.json`, `data/tips.json`.
The embedding model is downloaded at image build time (`KT_EMBED_OFFLINE=1` at run time).

NOT in git, built on the admin's computer from the textbooks and copied next to `docker-compose.yml`
(compose bind-mounts them read-only; if a folder is missing the app still starts and degrades):

| folder | what it holds | if missing |
| --- | --- | --- |
| `data/book/` | ingested book text per book | unit text falls back to packs |
| `data/index/` | merged search index | search uses the packs only |
| `data/exercises/` | exercise text, and `keys/` with the answer keys | exercise lookup says it is not loaded |
| `data/figures/` | page figures | cards show no figures |

Never copy `data/source/` (the PDFs) to the server, and never commit any of these folders.

## Environment (`.env` next to the compose file, or the host environment)

    GEMINI_API_KEY=...            # a key made only for this deployment; billing on if the UK or EEA may use it
    KT_EVALUATION=1               # 18+ confirmation, noindex (set in docker-compose.yml)
    KT_VOICE_PROVIDER=gemini      # (set in docker-compose.yml)
    KT_DEMO_FAMILIES=1            # a separate empty family per browser (set in docker-compose.yml)
    KT_TRUST_PROXY=1              # behind a reverse proxy: rate limits use the real client address
    AUTH_ALLOWED_ORIGINS=https://<public host>   # extra allowed origin; the same host is always allowed
    KT_DEPLOYMENT_DAILY_SPEECH_SECONDS / KT_DEPLOYMENT_DAILY_TTS_CHARS / KT_DEPLOYMENT_DAILY_AI_CALLS
                                  # daily totals for everyone together (defaults in .env.example)

There is no session secret to configure: sessions are random tokens stored hashed in SQLite.
`SARVAM_API_KEY` is not needed for this build.

## Reverse proxy and HTTPS

The microphone needs a secure context, so serve over HTTPS. The proxy must forward `Host` (or
`X-Forwarded-Host`), `X-Forwarded-Proto: https` (cookies are marked Secure from it) and
`X-Forwarded-For`, and must allow WebSocket upgrades on `/ws`. Origin checks compare the page's
origin with the forwarded host.

## First start and checks

    docker compose up -d --build
    curl -s http://127.0.0.1:8000/health          # {"status":"ok"}
    # in a browser over https: the 18+ screen, sign-up, Talk

State (profiles, history) lives in the `kt-state` volume; logs in `kt-logs`.

## If the image build stalls downloading packages

On some cloud virtual machines (seen on Azure) `pip` fails with read timeouts during `docker compose build`.
Two changes fixed it:

1. Set the Docker daemon's network MTU lower, in `/etc/docker/daemon.json`: `{"mtu": 1400}`, then restart Docker.
2. Build on the host network: add `network: host` under `build:` in the compose file (build only, not at run time).
