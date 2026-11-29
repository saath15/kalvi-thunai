# Browser voice client: what the frontend needs

The client in `frontend/src/voice/` has **no npm dependencies** beyond React (only `useVoice.ts`
imports `react`). Nothing to add to `package.json`.

- **Silero VAD** loads at run time from `frontend/public/vendor/vad/` (served at `/vendor/vad/`):
  `@ricky0123/vad-web` 0.0.31 and `onnxruntime-web` 1.31.1 dist files, copied unchanged (see
  `VERSIONS.txt`). They are fetched only on the first `start()`. If they fail to load, the client
  falls back to an RMS energy VAD and reports `vadMode: "rms"`.
- **AudioWorklet** source is inlined (Blob URL), so no extra public file or Vite plugin.
- **Vite dev proxy**: the client opens `ws(s)://<page host>/ws` by default. In dev, proxy it to
  FastAPI:

  ```js
  server: { proxy: { "/ws": { target: "ws://127.0.0.1:8000", ws: true } } }
  ```

  Or pass `new VoiceClient({ url: "ws://127.0.0.1:8000/ws" })` / `useVoice({ url })`.
- **Harness**: `frontend/voice-harness.html` loads `/src/voice/harness.ts` with no React. With the
  Vite dev server running, open `/voice-harness.html` (`?vad=rms` forces the energy VAD,
  `?ws=` overrides the socket URL). It is a test page; leave it out of the production build input.
- **TypeScript**: written for `strict`, `moduleResolution: "Bundler"`, `lib: ["DOM", "ES2020"]`.

## useVoice() shape

`useVoice(options?)` returns the app's `VoiceStateContext` fields with the same names:
`state` (`idle | listening | thinking | speaking | teaching`), `partial`, `final`, `appCaption`,
`level` (0..1), `keyNotSet`, `ready`, `error`, `start(profile?, {keyterms, mode}?)`, `stop()`,
`interrupt()`. Extras: `listening`, `userSpeaking` (local VAD, true from speech start to speech end), `connected`, `vadMode`, `lastBargeIn`, `latency`
(`ttsFirstAudioMs`, `partialMs`), `say(phrase, values?)`, `setMode()`, `setProfile()`, `client`.

Lesson mode (the server opens and closes STT itself): `send(msg)` sends any JSON text frame
(connecting first), `onMessage(fn)` sees every parsed server message including unknown types
(returns an unsubscribe function), and `openMic()` / `closeMic()` run mic, VAD and barge-in like
`start()` / `stop()` but never send `start` or `stop`. `openMic()` resolves `true` when the mic
is open; with no key it still unlocks audio output (cached clips play) and resolves `false`.

`state` becomes `speaking` when the first TTS chunk is scheduled for playback (about 30 ms
before it is heard), not at `tts.start`, and returns to listening, teaching or idle when playback
ends or is interrupted.

Call `start()` from a tap: it unlocks audio output and asks for the mic. With no speech key the mic
is never opened and `keyNotSet` becomes true.

Barge-in: while the app is speaking, 300 ms of loud speech (Silero speech frames, or RMS frames
in fallback) plus one partial STT word stops playback at once and returns to listening. With no STT
running, the VAD alone decides. `interrupt()` stops it immediately for a visible button.
