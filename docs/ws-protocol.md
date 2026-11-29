# /ws protocol (browser and server)

One WebSocket per open screen, at `ws(s)://<host>/ws`. Text frames are JSON objects with a
`type` field. Binary frames carry audio:

| Direction | Binary frame |
| --- | --- |
| browser to server | mic audio: 16 kHz, mono, signed 16-bit little-endian PCM. The browser sends 100 ms (3200 bytes) per frame. Any size is accepted. |
| server to browser | TTS audio: mono 16-bit PCM at the `sample_rate` of the preceding `tts.start`. Only sent between `tts.start` and `tts.end` of the same line. |

Key values never travel on this socket. `keys` fields are booleans.

## Browser to server

| type | fields | effect |
| --- | --- | --- |
| `ping` | | server replies `pong` |
| `start` | `keyterms`: list of English terms (up to 50, 64 chars each), `mode`: `"answer"` or `"teach"`, `profile` (optional, see below) | stores the profile if given, then opens the speech-to-text stream. Replies `stt.ready`, or `error` with `code: "key_not_set"` when there is no key, or `stt_unavailable` |
| `profile` | `profile`: `{display_name, class, medium, talk_language}` | stores the student context without starting. Replies `profile` with the cleaned value |
| `stop` | | closes the STT stream (the last final caption arrives first), then replies `stats` |
| `mode` | `mode`: `"answer"` or `"teach"` | `teach` turns on the pause fillers ("mm", "aprom enna?") |
| `vad` | `event`: `"speech_start"` or `"speech_end"`, `t`: browser ms (informational) | local VAD edges. They drive the silence timers and the speech-end to final-transcript latency |
| `say` | `phrase`: id from `data/phrases.json`, `values`: object for template fields (Tamil script) | speaks a fixed line. Unknown id: `error` `unknown_phrase` |
| `barge_in` | `id`: the line that was playing, `stop_ms`: how long the browser took to silence it | server cancels the TTS stream and replies `tts.stopped` |
| `playback` | `event`: `"ended"` or `"stopped"`, `id` | the browser finished (or cut) playing a line |

Anything else gets `error` with `code: "unknown_type"`. A text frame that is not JSON gets
`error` with `code: "bad_json"`.

### Profile

Optional student context so spoken lines can use the name and language later. All fields are
optional; unknown fields and bad values are dropped. It is kept in memory for the socket only and
never written to the latency log.

| field | type | kept when |
| --- | --- | --- |
| `display_name` | string | non-empty; spaces collapsed, cut to 40 chars |
| `class` | int (or digit string) | 6 to 10 |
| `medium` | string | `tamil` or `english` (case-insensitive) |
| `talk_language` | string | `tamil`, `tanglish` or `english` |

## Server to browser

| type | fields | meaning |
| --- | --- | --- |
| `hello` | `phase`, `demo_mode`, `keys` (a yes or no per service), `voice` {stt, tts, phrases} | first message on every socket. `voice.stt == false` means the Talk button must say "key not set" and not open the mic |
| `pong` | | reply to `ping` |
| `profile` | `profile` | the cleaned profile the server kept (reply to a `profile` message) |
| `stats` | `frames`, `bytes` | audio received since the last `stop` |
| `stt.ready` | `reconnected`: bool | STT stream open. `reconnected: true` after a drop, transcript kept |
| `stt.reconnecting` | `detail` | the STT socket dropped and is being reopened |
| `stt.closed` | | the STT stream ended |
| `vad` | `source: "stt"`, `event`, `utterance` | the speech service's own VAD edges, relayed |
| `caption` | `kind: "partial"`, `text`, `utterance` | live partial transcript |
| `caption` | `kind: "final"`, `text`, `utterance`, `transcript` | final transcript of one utterance, plus the whole transcript so far (survives reconnects) |
| `caption` | `kind: "app"`, `text`, `phrase` (id or null), `id` | the words of line `id`: always the **whole line so far**, so the page replaces that line's text and never appends. Shown even when TTS is down (captions fallback) |
| `tts.start` | `id`, `seq`, `last`, `sample_rate`, `text`, `cached` | one sentence starts. Binary audio follows |
| `tts.end` | `id`, `seq`, `last`, `ok`, `first_audio_ms`, `total_ms`, `audio_ms` | that sentence is fully sent. `ok: false` is followed by an `error` |
| `tts.stopped` | `id`, `reason`: `"barge_in"` or `"replaced"` | the line was cut short. Drop any audio of that `id` still arriving |
| `orb` | `state`: `idle`, `listening`, `thinking`, `speaking`, `teaching` | orb hint from the server (for example `thinking` during scoring) |
| `error` | `feature` (`stt`, `tts`, absent for protocol errors), `code`, `detail`, `fatal` (stt only) | see codes below |

### Error codes

| code | from | meaning |
| --- | --- | --- |
| `key_not_set` | stt, tts | the speech key is not set. Cached clips still play |
| `stt_unavailable` | stt | could not open or reopen the STT socket |
| `invalid_subscription_key`, `invalid_request`, `inactivity_timeout`, ... | stt | relayed from the speech service's `error` event |
| `tts_unavailable`, `http_<status>` | tts | the TTS request failed. The caption was already shown |
| `not_tamil_script`, `too_long`, `empty_text` | tts | the line breaks the TTS rules (Tamil script only, 2500 chars max) |
| `unknown_phrase`, `bad_phrase_values` | tts | bad `say` request |

## Timing rules the server applies

- Scoring filler: `VoiceSession.think(work)` sends `orb: thinking`, speaks `thinking` within 1 s
  (at 0.6 s) and repeats it at 4 s and 8 s if the result is not in.
- Teach mode: after the first word, a pause of 2 s or more speaks `filler_mm` or `filler_aprom`,
  at most once per 10 s. Filler playback does not reset the silence timer.
- Barge-in is decided in the browser: 300 ms or more of loud speech (Silero VAD and RMS) plus at
  least one partial caption word since the line started. The browser stops playback at once,
  then sends `barge_in`.
- The STT client sends 100 ms of silence when no mic audio has gone out for 15 s, so the service's
  60 s inactivity close never hits.

## Latency log

Each event appends one line to `logs/sessions.jsonl` (timings only, no transcript text):
`stt_final` (`speech_end_to_final_ms`), `tts` (`first_audio_ms`, `total_ms`, `cached`),
`barge_in` (`client_stop_ms`, `server_cancel_ms`), `think` (`first_filler_ms`, `result_ms`),
`pause_filler`, `stt_reconnect`.

## For the state machine

Drive a `VoiceSession` (app/voice/session.py): `session.profile` (cleaned dict), `say_phrase(id, values)`, `speak(text)`,
`wait_speaking()`, `think(awaitable)`, `start_listening(keyterms, mode)`, `stop_listening()`,
`set_mode()`. `session.stt.transcript` holds the transcript so far. Browser side:
`frontend/src/voice/` (`VoiceClient`, `useVoice()`), typed against this document in `protocol.ts`.
See docs/voice-client-deps.md.

## Opening on a topic, and teaching (inside the talk)

| direction | message | what |
| --- | --- | --- |
| browser to server | `start` with `topic`: a topic id (`c9-mat-1.4`) or `{"subject": "...", "unit_no": 3}` | the talk opens on that topic (a tapped topic in Books, Home or Progress) |
| server to browser | `talk.teach` `state: "listening"`, `topic` | the student said they will explain it; the voice listens |
| server to browser | `talk.teach` `state: "done"`, `topic`, `points`: [{`point`, `status`: `covered`, `partly` or `missing`}] | what came through in their own words; shown as a note in the chat |

Starting and finishing are typed actions the voice model calls (`start_teaching`, `finish_teaching`,
`app/voice/tools.py`), so there is no list of trigger phrases. The book's key points are judged from
the words the student actually said (`app/voice/teaching.py`) and saved to their progress.

## Lists and settings changed by voice

| direction | message | what |
| --- | --- | --- |
| server to browser | `data.changed` `kinds`: [`todos`, `notes`, `progress`, `profile`] | refetch those at once |
| server to browser | `data.added` `item`: {`kind`: `todo` or `note`, `id`, `title`, `due`?, `todo_kind`?} | a chip in the talk with Undo |

## Sign-in and limits (app/security/wsguard.py)

- The handshake is refused for another site's Origin (4403).
- With a student session: full protocol. One socket per student (the older one gets
  `{"type":"error","code":"replaced"}` and closes with 4409), 20 minutes per connection (4000),
  closed after 5 idle minutes (4408), 30 minutes of speech a day (`daily_limit`). The browser
  sends `ping` every 5 seconds; 15 silent seconds close the session (4411, `heartbeat_lost`) and
  cancel speech and transcription. Logging out
  ends it at the next `start` or `say` message (4401).
- Without a session (spoken sign-up only): `ping`, `profile`, `start` and `mode` (answer only),
  `stop`, `vad`, `playback`, `barge_in`. Anything else answers `sign_in_required`. 150 seconds,
  12 sockets per address per 10 minutes, 10 minutes of speech a day shared by everyone.
- Text frames up to 16 KB, audio frames up to 64 KB (4413); audio at most twice real time after a
  12 second burst, 20 text messages a second after a burst of 120 (4429).
- `KT_WS_ALLOW_ANON=1` lifts the sign-in rules for tests and local scripts. Never set it on a server.

## Live voice

Used only through the provider gate (`app/provider.py`): adult evaluators behind the 18+ confirmation
in the evaluation build (`KT_EVALUATION=1`), or the owner's own test on the same computer.
`start` (talk mode) opens it and answers with a `notice`; the audio and caption messages are
unchanged. If it cannot connect or drops, the server sends `{"type":"notice","code":"backup_voice"}`
and continues on the other speech path.

## Talk mode (app/voice/talk.py)

The page may play `GET /api/clips/hello` (signed in, WAV in the socket's own voice) as soon as Talk is
tapped, and then send `"heard_hello": true` in `start`, so the greeting does not say hello twice.

`{"type":"start","mode":"talk"}` (signed in, no lesson running) opens a conversation: a cached hello
and a personal greeting are spoken, then every final transcript gets a spoken reply, streamed
sentence by sentence as one line (several `tts.start`/`tts.end` pairs with `last:false`, then a
closing `tts.end` with `last:true`). Turn end is 700 ms of silence. New words or `barge_in` cancel
the reply. Waiting is shown on screen (`orb` thinking), never spoken. The model starts early on a partial
that stays unchanged for 0.4 s and is reused if the final words match.

`{"type":"talk.card","card":{...}}` (server to browser, live voice): the unit, section or
unit list the voice just opened, in the answer card shape of docs/api-explain.md. Shown in the
thread; a card with the same title as the last one is not repeated.

### Tap paths (every step without speaking)

| step | what the UI shows | tap sends |
| --- | --- | --- |
| topic (`listen kind=topic`, `topic_confirm`, `topic_cards`) | topic cards | `lesson.pick {topic_id}` |
| confirm topic, story offer, unsure "did you say", prerequisite offer (`listen kind=confirm`) | Yes / No | `lesson.confirm {yes}` |
| story (`story`, `listen kind=story_tail`) | "Tell it again" | `lesson.repeat` |
| any question | "Say it again" | `lesson.repeat` |
| teach (`listen kind=teach`) | big "Mudinjidhu / I'm done" | `lesson.turn_end` |
| gap probe, check question (`listen kind=probe`) | "Simpler please", "I don't know" | `lesson.simpler`, `lesson.skip` |
| book exercise hint | "Show the answer" | `lesson.show_answer` |
| distress pause (`distress`, `paused`) | Tele-MANAS 14416 card, Resume | `lesson.resume` |
| STT down (`stt_down`) | topic cards, Retry | `lesson.pick`, `lesson.retry` |
| anywhere | Stop | `lesson.stop` |

Only the teach-back itself and probe answers need the student's voice; everything else can be tapped
(`tests/brain/test_rules.py::test_every_lesson_step_can_be_driven_by_taps`).


## Ending a conversation and the screen (live voice)

- `{"type":"session.ended"}` (server to browser): the student said goodbye (the model calls `end_session`),
  the goodbye was spoken in full, and the live voice is closed and summarised. The page stops the mic, lets the
  sound finish and shows a card with "Start again". A new `start` opens a fresh conversation.
- `{"type":"screen","route","subject","unit_no","topic_id","lesson_step","page","card_on_screen","exercise":{...}}`
  (browser to server, any time): what the student is looking at; cleaned and bounded by app/voice/screen.py.
  The voice reads it with the `get_screen` tool and gets it in its context at the start and on changes.
