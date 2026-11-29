// Playback queue for TTS audio: mono 16-bit PCM chunks scheduled back to back on one
// AudioContext, the only audio output in the app. One line sounds at a time: a new line silences
// whatever is still playing, and stop() silences everything at once and drops late chunks.

export interface StopResult {
  wasPlaying: boolean;
  /** Time spent in stop() plus the context's reported output latency: when the speaker goes quiet. */
  stopMs: number;
}

export class PcmPlayer {
  private ctx: AudioContext | null = null;
  private sources = new Set<AudioBufferSourceNode>();
  private next = 0;
  private rate = 24000;
  private done = true;
  private muted = false;
  private stoppedId: string | null = null;
  id: string | null = null;
  playing = false;

  constructor(
    private readonly onStart: (id: string | null) => void = () => undefined,
    private readonly onIdle: (id: string | null, how: "ended" | "stopped") => void = () => undefined
  ) {}

  /** Create or resume the output context. Call it inside a user gesture (the Talk tap). */
  unlock(): AudioContext {
    if (!this.ctx) this.ctx = new AudioContext();
    if (this.ctx.state === "suspended") void this.ctx.resume();
    return this.ctx;
  }

  begin(id: string, sampleRate: number): void {
    this.unlock();
    if (this.id !== id && !(this.id?.startsWith("rec-") && !id.startsWith("rec-"))) {
      // The newest line wins: the previous one may still be sounding after its stream ended.
      // A recorded opening line is different: the first real line plays right after it.
      this.silence();
      this.playing = false; // so onStart fires again for this line
    }
    this.id = id;
    this.rate = sampleRate || 24000;
    this.muted = id === this.stoppedId;
    this.done = this.muted;
  }

  push(buf: ArrayBuffer): void {
    const ctx = this.ctx;
    if (!ctx || this.muted) return;
    const pcm = new Int16Array(buf);
    if (!pcm.length) return;
    const audio = ctx.createBuffer(1, pcm.length, this.rate);
    const ch = audio.getChannelData(0);
    for (let i = 0; i < pcm.length; i++) ch[i] = pcm[i] / 32768;
    const src = ctx.createBufferSource();
    src.buffer = audio;
    src.connect(ctx.destination);
    const at = Math.max(ctx.currentTime + 0.03, this.next);
    src.start(at);
    this.next = at + audio.duration;
    this.sources.add(src);
    src.onended = () => {
      this.sources.delete(src);
      this.checkIdle();
    };
    if (!this.playing) {
      this.playing = true;
      this.onStart(this.id);
    }
  }

  /** The last sentence of the current line has been fully received. */
  finish(): void {
    this.done = true;
    this.checkIdle();
  }

  /** Stop every queued and playing piece of audio and start the schedule again from now. */
  private silence(): void {
    for (const s of this.sources) {
      s.onended = null;
      try {
        s.stop();
      } catch {
        /* already stopped */
      }
    }
    this.sources.clear();
    this.next = 0;
  }

  stop(): StopResult {
    const t0 = performance.now();
    this.silence();
    this.stoppedId = this.id;
    this.muted = true;
    this.done = true;
    const wasPlaying = this.playing;
    this.playing = false;
    const ctx = this.ctx;
    const outMs = ctx ? ((ctx.baseLatency || 0) + ((ctx as AudioContext & { outputLatency?: number }).outputLatency || 0)) * 1000 : 0;
    if (wasPlaying) this.onIdle(this.id, "stopped");
    return { wasPlaying, stopMs: Math.round((performance.now() - t0 + outMs) * 10) / 10 };
  }

  private checkIdle(): void {
    if (this.done && this.sources.size === 0 && this.playing) {
      this.playing = false;
      this.onIdle(this.id, "ended");
    }
  }

  /** A new connection numbers its lines from the start again, so old ids mean nothing. */
  forget(): void {
    this.silence();
    this.id = null;
    this.stoppedId = null;
    this.muted = false;
    this.playing = false;
  }

  async close(): Promise<void> {
    this.stop();
    this.forget();
    const ctx = this.ctx;
    this.ctx = null; // a later line gets a fresh context, never the closing one
    if (ctx) await ctx.close().catch(() => undefined);
  }
}
