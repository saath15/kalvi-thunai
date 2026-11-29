// VoiceClient ties the pieces together: socket, mic capture, VAD, TTS playback and barge-in.
// Framework-agnostic: subscribe() + getSnapshot() fit React's useSyncExternalStore.
import { MicCapture } from "./capture";
import { PcmPlayer } from "./player";
import type { Mode, OrbState, Profile, ServerMessage } from "./protocol";
import { VoiceSocket, defaultSocketUrl } from "./socket";
import { RmsVad, Vad, VadEvents, VadMode, createSileroVad } from "./vad";

/** Shown when the voice provider cannot answer (quota, credit or network). */
export const VOICE_RESTING = "Thunai's voice is resting. Try again in a minute.";

export interface BargeInOptions {
  /** Loud speech needed while the app talks before it stops. Spec: 300 ms. */
  minSpeechMs: number;
  /**
   * Also wait for one partial STT word (product spec rule). Only applied while STT is running;
   * with no STT (key not set) the VAD alone decides.
   */
  requirePartialWord: boolean;
  /** RMS floor so a quiet TV does not count as speech (0..1). */
  minRms: number;
}

export interface VoiceClientOptions {
  url?: string; // default: same origin /ws
  assetPath?: string; // vendored VAD files, default /vendor/vad/
  vad?: "auto" | "silero" | "rms";
  bargeIn?: Partial<BargeInOptions>;
}

export interface BargeInRecord {
  trigger: "voice" | "button";
  stopMs: number;
  at: number;
}

export interface VoiceSnapshot {
  state: OrbState;
  connected: boolean;
  /** The real client is present and the server answered (false until the first hello). */
  ready: boolean;
  listening: boolean; // mic open
  /** The student is talking right now, per the local VAD (instant, before any caption). */
  userSpeaking: boolean;
  keyNotSet: boolean;
  partial: string;
  final: string; // the student's transcript so far
  appCaption: string; // the line the app is speaking
  level: number; // 0..1 mic level for a meter or waveform
  vadMode: VadMode;
  error: string | null;
  lastBargeIn: BargeInRecord | null;
  latency: { ttsFirstAudioMs: number | null; partialMs: number | null };
}

type Listener = () => void;
export type RawListener = (m: { type: string } & Record<string, unknown>) => void;

const INITIAL: VoiceSnapshot = {
  state: "idle",
  connected: false,
  ready: false,
  listening: false,
  userSpeaking: false,
  keyNotSet: false,
  partial: "",
  final: "",
  appCaption: "",
  level: 0,
  vadMode: "off",
  error: null,
  lastBargeIn: null,
  latency: { ttsFirstAudioMs: null, partialMs: null },
};

export class VoiceClient {
  private snap: VoiceSnapshot = INITIAL;
  private listeners = new Set<Listener>();
  private rawListeners = new Set<RawListener>();
  private socket: VoiceSocket;
  private mic: MicCapture;
  private player: PcmPlayer;
  private vad: Vad | null = null;
  private rmsVad: RmsVad | null = null;
  private opts: Required<Omit<VoiceClientOptions, "bargeIn">> & { bargeIn: BargeInOptions };
  private mode: Mode = "answer";
  private sttRunning = false;
  private loudMs = 0;
  private lastRms = 0;
  private partialSincePlay = false;
  private speechStartAt: number | null = null;
  private sayAt: number | null = null;
  private serverOrb: OrbState | null = null;

  constructor(options: VoiceClientOptions = {}) {
    this.opts = {
      url: options.url ?? defaultSocketUrl(),
      assetPath: options.assetPath ?? "/vendor/vad/",
      vad: options.vad ?? "auto",
      bargeIn: { minSpeechMs: 300, requirePartialWord: true, minRms: 0.01, ...options.bargeIn },
    };
    this.socket = new VoiceSocket(this.opts.url, {
      message: (m) => this.handleMessage(m),
      audio: (pcm) => this.onAudio(pcm),
      close: () => this.onClose(),
    });
    this.mic = new MicCapture((pcm, rms) => this.onFrame(pcm, rms));
    this.player = new PcmPlayer(
      () => this.update({ state: "speaking" }),
      (id, how) => {
        this.socket.send({ type: "playback", event: how, id });
        this.update({ state: this.restingState() });
      }
    );
  }

  // ---- store --------------------------------------------------------------------------------
  subscribe = (fn: Listener): (() => void) => {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  };

  getSnapshot = (): VoiceSnapshot => this.snap;

  private update(patch: Partial<VoiceSnapshot>): void {
    let changed = false;
    for (const k of Object.keys(patch) as (keyof VoiceSnapshot)[]) {
      if (this.snap[k] !== patch[k]) changed = true;
    }
    if (!changed) return;
    this.snap = { ...this.snap, ...patch };
    this.listeners.forEach((fn) => fn());
  }

  private restingState(): OrbState {
    if (this.serverOrb === "thinking") return "thinking";
    if (!this.snap.listening) return "idle";
    return this.mode === "teach" ? "teaching" : "listening";
  }

  // ---- public API ---------------------------------------------------------------------------
  /** Connect without opening the mic (to learn whether keys are set). */
  async connect(): Promise<void> {
    const fresh = !this.socket.open;
    const hello = await this.socket.connect();
    if (fresh) this.player.forget();
    this.update({ connected: true, ready: true, keyNotSet: !hello.voice.stt });
  }

  /**
   * Open the mic and start STT. Call from a user gesture (it also unlocks audio output).
   * With no Sarvam key the mic stays closed and keyNotSet becomes true.
   */
  async start(profile?: Profile, opts: { keyterms?: string[]; mode?: Mode; heardHello?: boolean } = {}): Promise<void> {
    this.mode = opts.mode ?? this.mode;
    const opened = await this.openMic();
    if (!opened) {
      if (profile && this.snap.keyNotSet) this.socket.send({ type: "profile", profile });
      return;
    }
    this.socket.sendRaw({ type: "start", keyterms: opts.keyterms ?? [], mode: this.mode, profile, ...(opts.heardHello ? { heard_hello: true } : {}) });
  }

  /** Close the mic and the STT stream (the last final caption still arrives). */
  async stop(): Promise<void> {
    this.socket.send({ type: "stop" });
    this.sttRunning = false;
    await this.closeMic();
  }

  /**
   * Mic, VAD and barge-in without sending start (lesson mode: the server opens STT itself).
   * Call from a tap. With no key the player is still unlocked (cached clips play) and the mic
   * is skipped. Resolves true when the mic is open.
   */
  async openMic(): Promise<boolean> {
    this.player.unlock();
    try {
      await this.connect();
    } catch {
      this.update({ error: "Cannot reach the server", state: "idle" });
      return false;
    }
    if (this.snap.keyNotSet) {
      this.update({ error: "key not set", state: this.player.playing ? "speaking" : "idle" });
      return false;
    }
    if (this.mic.running) return true;
    try {
      const stream = await this.mic.start();
      this.update({ listening: true, error: null });
      if (!this.player.playing) this.update({ state: this.restingState() });
      void this.startVad(stream);
      return true;
    } catch (err) {
      const name = (err as DOMException)?.name;
      this.update({ error: name === "NotAllowedError" ? "Microphone permission is needed" : "Could not start the microphone" });
      return false;
    }
  }

  /** Close mic and VAD without sending stop (lesson mode). */
  async closeMic(): Promise<void> {
    await this.vad?.destroy().catch(() => undefined);
    this.vad = null;
    this.rmsVad = null;
    await this.mic.stop();
    this.update({ listening: false, userSpeaking: false, level: 0, vadMode: "off", state: this.player.playing ? "speaking" : "idle" });
  }

  /** Send any JSON text frame (for example lesson.* messages). Connects first if needed. */
  async send(msg: { type: string } & Record<string, unknown>): Promise<void> {
    try {
      await this.connect();
    } catch {
      this.update({ error: "Cannot reach the server" });
      return;
    }
    this.socket.sendRaw(msg);
  }

  /** Listen to every parsed server text message, including types this client does not know. */
  onMessage(fn: RawListener): () => void {
    this.rawListeners.add(fn);
    return () => this.rawListeners.delete(fn);
  }

  /** Stop the app's voice now (for a visible Interrupt button). Returns the stop time in ms. */
  interrupt(): number {
    return this.bargeIn("button");
  }

  setMode(mode: Mode): void {
    this.mode = mode;
    this.socket.send({ type: "mode", mode });
    if (!this.player.playing) this.update({ state: this.restingState() });
  }

  setProfile(profile: Profile): void {
    this.socket.send({ type: "profile", profile });
  }

  /** Speak a fixed line from data/phrases.json. */
  say(phrase: string, values?: Record<string, string>): void {
    this.player.unlock();
    this.sayAt = performance.now();
    this.socket.send({ type: "say", phrase, values });
  }

  /**
   * Everything off at once: sound, microphone, voice detection and the socket. Used when the
   * student leaves (log out, switch student, hidden tab, closed page). The sound, the mic tracks
   * and the socket stop before this returns, so it also works inside pagehide.
   */
  stopAll(): void {
    void this.player.close();
    this.sttRunning = false;
    this.socket.send({ type: "stop" });
    void this.closeMic().catch(() => undefined);
    this.socket.close();
    this.update({ connected: false, listening: false, userSpeaking: false, level: 0, state: "idle", partial: "" });
  }

  /** Play a recorded reply (a WAV, or anything the browser can decode) through the one player. */
  async playRecorded(data: ArrayBuffer, id = `rec-${Date.now()}`): Promise<void> {
    const ctx = this.player.unlock();
    let pcm: Int16Array;
    let rate: number;
    const wav = parseWav(data);
    if (wav) {
      pcm = wav.pcm;
      rate = wav.rate;
    } else {
      const audio = await ctx.decodeAudioData(data.slice(0));
      const ch = audio.getChannelData(0);
      pcm = new Int16Array(ch.length);
      for (let i = 0; i < ch.length; i++) pcm[i] = Math.max(-1, Math.min(1, ch[i])) * 32767;
      rate = audio.sampleRate;
    }
    this.player.begin(id, rate);
    this.player.push(pcm.buffer as ArrayBuffer);
    this.player.finish();
  }

  async destroy(): Promise<void> {
    this.stopAll();
  }

  // ---- internals ----------------------------------------------------------------------------
  private async startVad(stream: MediaStream): Promise<void> {
    const events: VadEvents = {
      speechStart: () => this.onSpeechEdge("speech_start"),
      speechEnd: () => this.onSpeechEdge("speech_end"),
      frame: (isSpeech, ms) => this.onLoudness(isSpeech && this.lastRms >= this.opts.bargeIn.minRms, ms),
    };
    this.rmsVad = new RmsVad(events);
    this.update({ vadMode: "rms" });
    if (this.opts.vad === "rms") return;
    try {
      const silero = await createSileroVad(stream, events, { assetPath: this.opts.assetPath });
      if (!this.mic.running) {
        await silero.destroy();
        return;
      }
      this.vad = silero;
      this.rmsVad = null;
      this.update({ vadMode: "silero" });
    } catch (err) {
      // Simple energy VAD keeps the timers and barge-in working.
      this.update({ vadMode: "rms", error: this.opts.vad === "silero" ? "Silero VAD failed to load" : this.snap.error });
    }
  }

  private onFrame(pcm: ArrayBuffer, rms: number): void {
    this.lastRms = rms;
    this.socket.sendAudio(pcm);
    this.update({ level: Math.min(1, Math.round(rms * 600) / 100) });
    this.rmsVad?.feed(rms);
  }

  private onSpeechEdge(event: "speech_start" | "speech_end"): void {
    if (event === "speech_start") this.speechStartAt = performance.now();
    else this.loudMs = 0;
    this.update({ userSpeaking: event === "speech_start" });
    this.socket.send({ type: "vad", event, t: Math.round(performance.now()) });
  }

  private onLoudness(isLoud: boolean, frameMs: number): void {
    this.loudMs = isLoud ? this.loudMs + frameMs : 0;
    this.maybeBargeIn();
  }

  private maybeBargeIn(): void {
    if (!this.player.playing || this.loudMs < this.opts.bargeIn.minSpeechMs) return;
    if (this.opts.bargeIn.requirePartialWord && this.sttRunning && !this.partialSincePlay) return;
    this.bargeIn("voice");
  }

  private bargeIn(trigger: "voice" | "button"): number {
    const id = this.player.id;
    const { stopMs } = this.player.stop();
    this.socket.send({ type: "barge_in", id, stop_ms: stopMs });
    this.loudMs = 0;
    this.update({ lastBargeIn: { trigger, stopMs, at: Date.now() }, state: this.restingState() });
    return stopMs;
  }

  private onAudio(pcm: ArrayBuffer): void {
    if (this.sayAt !== null) {
      this.update({ latency: { ...this.snap.latency, ttsFirstAudioMs: Math.round(performance.now() - this.sayAt) } });
      this.sayAt = null;
    }
    this.player.push(pcm);
  }

  private onClose(): void {
    this.sttRunning = false;
    this.update({ connected: false, error: this.snap.listening ? "Connection closed" : this.snap.error });
    if (this.snap.listening) void this.stop();
  }

  private handleMessage(m: ServerMessage): void {
    for (const fn of this.rawListeners) {
      try {
        fn(m as unknown as { type: string } & Record<string, unknown>);
      } catch {
        /* a listener error must not break the voice loop */
      }
    }
    if ((m as { type: string }).type === "lesson.listen") this.sttRunning = true;
    switch (m.type) {
      case "stt.ready":
        this.sttRunning = true;
        break;
      case "stt.closed":
        this.sttRunning = false;
        break;
      case "session.ended":
        // the goodbye is still playing: stop listening, let the sound finish
        this.sttRunning = false;
        this.update({ listening: false, userSpeaking: false, partial: "" });
        void this.closeMic().catch(() => undefined);
        break;
      case "caption":
        if (m.kind === "partial") {
          if (m.text.trim()) {
            this.partialSincePlay = true;
            if (this.speechStartAt !== null) {
              this.update({ latency: { ...this.snap.latency, partialMs: Math.round(performance.now() - this.speechStartAt) } });
              this.speechStartAt = null;
            }
            this.maybeBargeIn();
          }
          this.update({ partial: m.text });
        } else if (m.kind === "final") {
          this.update({ final: m.transcript ?? m.text, partial: "" });
        } else {
          this.update({ appCaption: m.text });
        }
        break;
      case "tts.start":
        this.partialSincePlay = false;
        if (m.seq === 0 && m.text) this.serverOrb = null; // a line after "thinking" ends it
        this.player.begin(m.id, m.sample_rate);
        break;
      case "tts.end":
        if (m.last || !m.ok) this.player.finish();
        break;
      case "tts.stopped":
        // the server cut the line (it was interrupted or replaced): silence what is queued
        if (m.id === null || m.id === this.player.id) this.player.stop();
        break;
      case "orb":
        this.serverOrb = m.state === "thinking" ? "thinking" : null;
        this.update({ state: m.state });
        break;
      case "error":
        if (m.code === "key_not_set") this.update({ keyNotSet: true, error: "key not set" });
        else if (m.code === "voice_resting") this.update({ error: VOICE_RESTING });
        else this.update({ error: m.detail ? `${m.code}: ${m.detail}` : m.code });
        if (m.feature === "stt" && (m.code === "key_not_set" || m.fatal || m.code === "stt_unavailable")) {
          void this.stop();
        }
        break;
      default:
        break;
    }
  }
}

/** Mono 16-bit PCM out of a WAV file (first channel when stereo); null when it is not one. */
export function parseWav(data: ArrayBuffer): { pcm: Int16Array; rate: number } | null {
  const v = new DataView(data);
  const tag = (o: number) => String.fromCharCode(v.getUint8(o), v.getUint8(o + 1), v.getUint8(o + 2), v.getUint8(o + 3));
  if (data.byteLength < 44 || tag(0) !== "RIFF" || tag(8) !== "WAVE") return null;
  let off = 12;
  let rate = 0;
  let channels = 1;
  let bits = 16;
  while (off + 8 <= data.byteLength) {
    const id = tag(off);
    const size = v.getUint32(off + 4, true);
    if (id === "fmt ") {
      channels = v.getUint16(off + 10, true);
      rate = v.getUint32(off + 12, true);
      bits = v.getUint16(off + 22, true);
    } else if (id === "data") {
      if (bits !== 16 || !rate) return null;
      const n = Math.floor(Math.min(size, data.byteLength - off - 8) / 2 / channels);
      const pcm = new Int16Array(n);
      for (let i = 0; i < n; i++) pcm[i] = v.getInt16(off + 8 + i * 2 * channels, true);
      return { pcm, rate };
    }
    off += 8 + size + (size % 2);
  }
  return null;
}