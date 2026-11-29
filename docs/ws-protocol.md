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
| `start` | `keyterms`: list of English terms (up to 50, 64 chars each), `mode`: `"answer"` or `"teach"`, `profile` (optional, see below) | stores the profile if given, then opens the Sarvam STT stream (saaras:v4, codemix, ta-IN). Replies `stt.ready`, or `error` with `code: "key_not_set"` when there is no key, or `stt_unavailable` |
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
| `hello` | `phase`, `demo_mode`, `keys` {sarvam, gemini}, `voice` {stt, tts, phrases} | first message on every socket. `voice.stt == false` means the Talk button must say "key not set" and not open the mic |
| `pong` | | reply to `ping` |
| `profile` | `profile` | the cleaned profile the server kept (reply to a `profile` message) |
| `stats` | `frames`, `bytes` | audio received since the last `stop` |
| `stt.ready` | `reconnected`: bool | STT stream open. `reconnected: true` after a drop, transcript kept |
| `stt.reconnecting` | `detail` | the STT socket dropped and is being reopened |
| `stt.closed` | | the STT stream ended |
| `vad` | `source: "stt"`, `event`, `utterance` | Sarvam's own VAD edges, relayed |
| `caption` | `kind: "partial"`, `text`, `utterance` | live partial transcript |
| `caption` | `kind: "final"`, `text`, `utterance`, `transcript` | final transcript of one utterance, plus the whole transcript so far (survives reconnects) |
| `caption` | `kind: "app"`, `text`, `phrase` (id or null), `id` | the line the app is about to speak. Shown even when TTS is down (captions fallback) |
| `tts.start` | `id`, `seq`, `last`, `sample_rate`, `text`, `cached` | one sentence starts. Binary audio follows |
| `tts.end` | `id`, `seq`, `last`, `ok`, `first_audio_ms`, `total_ms`, `audio_ms` | that sentence is fully sent. `ok: false` is followed by an `error` |
| `tts.stopped` | `id`, `reason`: `"barge_in"` or `"replaced"` | the line was cut short. Drop any audio of that `id` still arriving |
| `orb` | `state`: `idle`, `listening`, `thinking`, `speaking`, `teaching` | orb hint from the server (for example `thinking` during scoring) |
| `error` | `feature` (`stt`, `tts`, absent for protocol errors), `code`, `detail`, `fatal` (stt only) | see codes below |

### Error codes

| code | from | meaning |
| --- | --- | --- |
| `key_not_set` | stt, tts | `SARVAM_API_KEY` is not set. Cached clips still play |
| `stt_unavailable` | stt | could not open or reopen the STT socket |
| `invalid_subscription_key`, `invalid_request`, `inactivity_timeout`, ... | stt | relayed from Sarvam's `error` event |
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
- The STT client sends 100 ms of silence when no mic audio has gone out for 15 s, so Sarvam's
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

## Lesson

The teach-back lesson (app/brain/) runs on the same socket. During a lesson the **server** opens
and closes the STT stream (keyterms = the topic's idea terms) and speaks every line; the browser
keeps streaming mic audio, sends its VAD edges (`vad`), `barge_in` and `playback` as usual, and
shows what the lesson events say. The browser does not send `start`/`stop` while a lesson runs.
Nothing a student says is written to a log; distress transcripts are kept nowhere.

### Browser to server

| type | fields | effect |
| --- | --- | --- |
| `lesson.start` | `topic_id` (a tapped card), `request` (topic words the router already heard), `revisit_id`, `mode`, `profile` (all optional) | starts a lesson. No topic: the greeting asks for one. `revisit_id`: starts at the flip (step 3). A second start while one runs: `error` `lesson_running` |
| `lesson.pick` | `topic_id` | the student tapped a topic card |
| `lesson.confirm` | `yes`: bool | the student tapped yes or no instead of speaking |
| `lesson.resume` | | ends the distress pause |
| `lesson.retry` | | STT was down: try again |
| `lesson.turn_end` | | **the big "Mudinjidhu / I'm done" control** shown during `lesson.listen kind=teach`. A pause never ends the teach turn, so this tap (or the student clearly saying they are done) is how it ends. Other turns end on their own timers; the tap ends them too |
| `lesson.simpler` | | the "Simpler please" button: one ladder level down for the current idea |
| `lesson.show_answer` | | book exercise: show the full answer now |
| `lesson.goto` | `step`: `"teach"` or `"check"` | jump: `teach` stops what is playing and opens the teach-back turn at once (no flip line); `check` scores what was explained so far and starts the probes (with nothing explained, every idea is probed). During the teach turn, `check` ends the turn and scores it. Ignored while the topic is being chosen. The same works by voice ("naan solli kudukkuren", "test pannu") through the typed `goto` intent. The server answers `lesson.goto {step, from_step}` |
| `lesson.repeat` | | the "say it again" tap: repeats the current question; after the story, tells the story again |
| `lesson.skip` | | the "I don't know / skip" tap on a question: counts as no answer (a probe miss), never during the teach turn |
| `lesson.stop` | | ends the lesson |

A control with no lesson running gets `error` `no_lesson`.

### Server to browser

| type | fields | meaning |
| --- | --- | --- |
| `lesson.state` | `step`: `topic`, `story`, `flip`, `teach`, `score`, `unsure`, `praise`, `gap`, `prerequisite`, `finish`; extra fields per step | where the lesson is |
| `lesson.listen` | `kind` (`topic`, `confirm`, `pick`, `story_tail`, `interrupt`, `teach`, `probe`), `end_silence_s`, `no_answer_s`, `max_s` | the mic turn that is open now (an `orb` hint follows: `teaching` for teach, else `listening`) |
| `lesson.topic_confirm` | `card` | the top topic card, asked by voice ("Page N, topic. Sari-ya?") |
| `lesson.topic_cards` | `cards` (up to 3) | misheard or unknown topic: show the closest cards (tap = `lesson.pick`) |
| `lesson.story_start` | `covers` (idea ids the story tells), `total`, `story` | a story begins. It covers 3-4 ideas, not all |
| `lesson.story` | `index`, `total`, `idea_ids`, `text`, `prerequisite` (section id, early-class story only) | one story sentence is spoken |
| `lesson.nudge` | | 8 s silence before the first word ("Paravaala, onnu mattum sollu") |
| `lesson.live_scores` | `ideas` [{`idea_id`, `status`, `evidence`}], `covered` (ids) | while the student teaches, about every 5 s of new speech: turn those ideas green on the map as they go |
| `lesson.backchannel` | | a soft "mm" after a pause over 6 s (at most once per 15 s, never over a line being heard) |
| `lesson.wrap_up` | | the 4-minute teach cap was reached; a gentle wrap-up line plays and scoring starts |
| `lesson.noise` | | 4+ s of voice with under 3 words: the noise line plays, the words are ignored |
| `lesson.thinking` | | scoring started (`orb: thinking`); the filler already plays |
| `lesson.scores` | `ideas` [{`idea_id`, `status`, `evidence`}], `source` (`llm` or `fallback`), `transcript`, `accepted_terms` [{`heard`, `term`}] | scored teach-back. Evidence always quotes the transcript |
| `lesson.caption_fix` | `before`, `after`, `transcript` | a correction ("illa, X-nu sonnen") replaced misheard words; a rescore follows |
| `lesson.unsure_resolved` | `term`, `covered` | "<term>-nu sonniya?" answered yes |
| `lesson.gap_kind` | `idea_id`, `told` | the next gap idea, and whether the story told it (if not, "indha vishayam naan sollala, unga book-la irukku") |
| `lesson.gap_idea` | `idea_id`, `attempt` | a probe for that idea is asked (attempt 1-3) |
| `lesson.probe_score` | `idea_id`, `status`, `evidence` | the probe answer, rescored |
| `lesson.mini_story` | `idea_id`, `text` | the 40-60 word mini-story after two misses |
| `lesson.idea_update` | `idea_id`, `status` | the idea's status changed during the gap loop (the map turns greener) |
| `lesson.gap_found` | `idea_id`, `prerequisite` (card), `label` ("Class 7 > section"), `mastery`, `reason`, `gap_id`, `fixed` | early-class gap: the idea traces to an earlier section the student is weak in or never saw |
| `lesson.prerequisite` | `card`, `label` | the 1-minute prerequisite story starts |
| `lesson.gap_fixed` | `idea_id`, `section_id`, `gap_id` | the prerequisite was explained |
| `lesson.idea_map` | `topic`, `page`, `ideas` [{`idea_id`, `en`, `ta`, `status`, `first_status`, `evidence`, `page`}], `gaps` | step 7: green covered, amber partly, grey missing |
| `lesson.distress` | `helpline` ("14416"), `service` ("Tele-MANAS") | show Tele-MANAS; the lesson is paused |
| `lesson.paused` / `lesson.resumed` | | pause until `lesson.resume` |
| `lesson.stt_down` | `cards`, `retry: true` | STT down: show topic cards and a retry button |
| `lesson.stt_up` | | STT is back |
| `lesson.command` | `action`, `args`, `needs_confirmation` | a global command was heard (stop, repeat, slower, help, or one that leaves the lesson; the UI performs leaving actions) |
| `lesson.done` | `stopped` (null, `client`, `student`, `left:<action>`, `no_topic`), `saved`, `topic_id` | the lesson ended; `saved` means the progress store has it |
| `lesson.error` | `detail` | the lesson crashed (the socket stays open) |

### Lesson timing rules

Teach turn (B3): the mic stays open with live captions and pauses never end it. It ends on
`lesson.turn_end` (the done tap), when the student clearly says they have finished (LLM-typed
`finished`, no phrase list), or at the 4-minute cap counted from the first word (a gentle
wrap-up line). While they teach the app is silent except one soft "mm" after a pause over 6 s,
at most once per 15 s, never over a line being heard; the engine's 2 s pause fillers are off.
`lesson.live_scores` goes out about every 5 s of new speech. Before the first word: nudge at
8 s, story offer at 20 s. Probes end after 5 s of silence; 12 s with no answer is a miss. Short
answers end after 2 s of silence. The scoring filler plays at the turn end and again every 4 s.

## Sign-in and limits (app/security/wsguard.py)

- The handshake is refused for another site's Origin (4403).
- With a student session: full protocol. One socket per student (the older one gets
  `{"type":"error","code":"replaced"}` and closes with 4409), 20 minutes per connection (4000),
  closed after 5 idle minutes (4408), 30 minutes of speech a day (`daily_limit`). The browser
  sends `ping` every 5 seconds; 15 silent seconds close the session (4411, `heartbeat_lost`) and
  cancel speech, transcription and the lesson. Logging out
  ends it at the next `start`, `say` or `lesson.*` message (4401).
- Without a session (spoken sign-up only): `ping`, `profile`, `start` and `mode` (answer only),
  `stop`, `vad`, `playback`, `barge_in`. Anything else answers `sign_in_required`. 150 seconds,
  12 sockets per address per 10 minutes, 10 minutes of speech a day shared by everyone.
- Text frames up to 16 KB, audio frames up to 64 KB (4413); audio at most twice real time after a
  12 second burst, 20 text messages a second after a burst of 120 (4429).
- `KT_WS_ALLOW_ANON=1` lifts the sign-in rules for tests and local scripts. Never set it on a server.

## Gemini test voice (app/voice/gemini_live.py)

Off unless `KT_GEMINI_ADULT_TEST=1` and a Gemini key, and then only for a signed-in browser on the
same computer (loopback, `localhost` host, no proxy headers). Google's terms do not allow it for an
under-18 audience, so it is for the owner's own testing and never for students or a public link.
`start` (answer mode) opens it and answers `{"type":"notice","code":"gemini_test_voice"}`; the audio
and caption messages are unchanged. If it cannot connect or drops, the server sends
`{"type":"notice","code":"backup_voice"}` and continues on the Sarvam path.

## Talk mode (app/voice/talk.py)

The page may play `GET /api/clips/hello` (signed in, WAV in the socket's own voice) as soon as Talk is
tapped, and then send `"heard_hello": true` in `start`, so the greeting does not say hello twice.

`{"type":"start","mode":"talk"}` (signed in, no lesson running) opens a conversation: a cached hello
and a personal greeting are spoken, then every final transcript gets a spoken reply, streamed
sentence by sentence as one line (several `tts.start`/`tts.end` pairs with `last:false`, then a
closing `tts.end` with `last:true`). Turn end is 700 ms of silence. New words or `barge_in` cancel
the reply. Waiting is shown on screen (`orb` thinking), never spoken. The model starts early on a partial
that stays unchanged for 0.4 s and is reused if the final words match.

`{"type":"talk.card","card":{...}}` (server to browser, Gemini test voice): the unit, section or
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


## Ending a conversation and the screen (Gemini voice)

- `{"type":"session.ended"}` (server to browser): the student said goodbye (the model calls `end_session`),
  the goodbye was spoken in full, and the live voice is closed and summarised. The page stops the mic, lets the
  sound finish and shows a card with "Start again". A new `start` opens a fresh conversation.
- `{"type":"screen","route","subject","unit_no","topic_id","lesson_step","page","card_on_screen","exercise":{...}}`
  (browser to server, any time): what the student is looking at; cleaned and bounded by app/voice/screen.py.
  The voice reads it with the `get_screen` tool and gets it in its context at the start and on changes.
