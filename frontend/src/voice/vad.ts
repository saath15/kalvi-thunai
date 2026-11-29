// Voice activity detection. Silero (via the vendored @ricky0123/vad-web in /vendor/vad/) when it
// loads; otherwise a simple RMS energy detector fed from the capture frames.

export type VadMode = "off" | "silero" | "rms";

export interface VadEvents {
  speechStart: () => void;
  speechEnd: () => void;
  /** Every analysed frame: was it speech, and how long the frame was. */
  frame: (isSpeech: boolean, frameMs: number) => void;
}

export interface Vad {
  readonly mode: VadMode;
  destroy(): Promise<void>;
}

// Minimal shapes of the vendored globals (window.ort and window.vad).
interface MicVadInstance {
  listening: boolean;
  start(): Promise<void>;
  destroy(): Promise<void>;
}
interface VadGlobal {
  MicVAD: { new: (options: Record<string, unknown>) => Promise<MicVadInstance> };
}
declare global {
  interface Window {
    ort?: { env: { wasm: { numThreads: number; wasmPaths?: string } } };
    vad?: VadGlobal;
  }
}

function loadScript(src: string): Promise<void> {
  return new Promise((resolve, reject) => {
    if (document.querySelector(`script[data-kalvi-src="${src}"]`)) return resolve();
    const s = document.createElement("script");
    s.src = src;
    s.dataset.kalviSrc = src;
    s.onload = () => resolve();
    s.onerror = () => reject(new Error(`could not load ${src}`));
    document.head.appendChild(s);
  });
}

export interface SileroOptions {
  assetPath?: string; // where the vendored files are served, default /vendor/vad/
  positiveSpeechThreshold?: number;
  negativeSpeechThreshold?: number;
  redemptionMs?: number;
  minSpeechMs?: number;
}

/** Loads Silero VAD lazily from the vendored files. Throws if anything fails to load. */
export async function createSileroVad(
  stream: MediaStream,
  events: VadEvents,
  opts: SileroOptions = {}
): Promise<Vad> {
  const base = opts.assetPath ?? "/vendor/vad/";
  await loadScript(base + "ort.wasm.min.js");
  await loadScript(base + "bundle.min.js");
  if (!window.ort || !window.vad) throw new Error("VAD scripts loaded but globals are missing");
  window.ort.env.wasm.numThreads = 1; // no SharedArrayBuffer or cross-origin isolation needed
  const micVad = await window.vad.MicVAD.new({
    model: "v5",
    baseAssetPath: base,
    onnxWASMBasePath: base,
    getStream: async () => stream,
    pauseStream: async () => undefined,
    resumeStream: async () => stream,
    positiveSpeechThreshold: opts.positiveSpeechThreshold ?? 0.5,
    negativeSpeechThreshold: opts.negativeSpeechThreshold ?? 0.35,
    redemptionMs: opts.redemptionMs ?? 400,
    minSpeechMs: opts.minSpeechMs ?? 160,
    onSpeechStart: () => events.speechStart(),
    onSpeechEnd: () => events.speechEnd(),
    onVADMisfire: () => events.speechEnd(),
    onFrameProcessed: (p: { isSpeech: number }) => events.frame(p.isSpeech > (opts.positiveSpeechThreshold ?? 0.5), 32),
  });
  if (!micVad.listening) await micVad.start();
  return { mode: "silero", destroy: () => micVad.destroy() };
}

/** Energy VAD: 200 ms above the threshold starts speech, 500 ms below ends it. */
export class RmsVad implements Vad {
  readonly mode = "rms" as const;
  private speaking = false;
  private loud = 0;
  private quiet = 0;

  constructor(private readonly events: VadEvents, private readonly threshold = 0.015, private readonly frameMs = 100) {}

  feed(rms: number): void {
    const isLoud = rms > this.threshold;
    this.loud = isLoud ? this.loud + 1 : 0;
    this.quiet = isLoud ? 0 : this.quiet + 1;
    if (!this.speaking && this.loud >= 2) {
      this.speaking = true;
      this.events.speechStart();
    } else if (this.speaking && this.quiet >= 5) {
      this.speaking = false;
      this.events.speechEnd();
    }
    this.events.frame(isLoud, this.frameMs);
  }

  async destroy(): Promise<void> {
    if (this.speaking) {
      this.speaking = false;
      this.events.speechEnd();
    }
  }
}
