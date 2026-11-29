// Mic capture: AudioWorklet turns the mic into 16 kHz mono 16-bit PCM, posted every 100 ms
// with the frame's RMS level. The worklet itself is frontend/public/pcm-capture-worklet.js.

export const FRAME_MS = 100;
export const MIC_CONSTRAINTS: MediaTrackConstraints = {
  echoCancellation: true,
  noiseSuppression: true,
  autoGainControl: true,
  channelCount: 1,
};

export type FrameHandler = (pcm: ArrayBuffer, rms: number) => void;

// A real file in frontend/public/. The Content-Security-Policy governs worklets with script-src,
// which allows this server only (no blob: URLs).
export const workletUrl = "/pcm-capture-worklet.js";

export class MicCapture {
  stream: MediaStream | null = null;
  private ctx: AudioContext | null = null;
  private node: AudioWorkletNode | null = null;

  constructor(private readonly onFrame: FrameHandler) {}

  get running(): boolean {
    return this.stream !== null;
  }

  async start(): Promise<MediaStream> {
    if (this.stream) return this.stream;
    const stream = await navigator.mediaDevices.getUserMedia({ audio: MIC_CONSTRAINTS });
    try {
      const ctx = new AudioContext();
      await ctx.audioWorklet.addModule(workletUrl);
      const src = ctx.createMediaStreamSource(stream);
      const node = new AudioWorkletNode(ctx, "kalvi-pcm-capture");
      node.port.onmessage = (ev: MessageEvent<{ pcm: ArrayBuffer; rms: number }>) =>
        this.onFrame(ev.data.pcm, ev.data.rms);
      src.connect(node);
      if (ctx.state === "suspended") await ctx.resume();
      this.ctx = ctx;
      this.node = node;
      this.stream = stream;
      return stream;
    } catch (err) {
      stream.getTracks().forEach((t) => t.stop());
      throw err;
    }
  }

  async stop(): Promise<void> {
    // The tracks first, before any await: the browser's mic light goes off even if the page is closing.
    this.stream?.getTracks().forEach((t) => t.stop());
    this.stream = null;
    this.node?.port.close();
    this.node = null;
    const ctx = this.ctx;
    this.ctx = null;
    if (ctx) await ctx.close().catch(() => undefined);
  }
}
