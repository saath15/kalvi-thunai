// VoiceState: the small contract between the UI (orb, captions, mic buttons) and the voice
// engine. The useVoice() hook (frontend/src/voice/) plugs in by providing this
// shape; until it merges, PlaceholderVoiceProvider holds the state for UI work only.
import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from "react";

export type OrbState = "idle" | "listening" | "thinking" | "speaking" | "teaching";
export const ORB_STATES: OrbState[] = ["idle", "listening", "thinking", "speaking", "teaching"];

export interface VoiceState {
  state: OrbState;
  /** Live words while the student speaks. */
  partial: string;
  /** Last finished thing the student said. */
  final: string;
  /** What the app is saying now (caption of its speech). */
  appCaption: string;
  /** Mic level 0..1 (drives the waveform). */
  level: number;
  /** The student is speaking right now (client VAD speech start, 0 ms; before any caption). */
  hearing?: boolean;
  /** Talk was tapped and the speech service is still starting (until stt.ready). */
  connecting?: boolean;
  /** Server has no provider key, so voice features are off. */
  keyNotSet: boolean;
  /** True when a real voice client is plugged in (false for the placeholder). */
  ready: boolean;
  error: string | null;
  start(): void;
  stop(): void;
  /** Stop the app talking right now (barge-in). */
  interrupt(): void;
  /** Capture one utterance and resolve with its final transcript (sign-up answers). */
  listenOnce?(opts?: { keyterms?: string[]; timeoutMs?: number }): Promise<string>;
  /** Speak a fixed phrase (intro narration). No-op without a voice client. */
  say?(phrase: string, values?: Record<string, string>): void;
  /** Lesson transport (same socket): send any JSON message, hear every server message. */
  send?(msg: { type: string } & Record<string, unknown>): void;
  onMessage?(fn: (m: { type: string } & Record<string, unknown>) => void): () => void;
  /** Mic + VAD + barge-in without asking the server to start STT (the lesson server does). */
  openMic?(): Promise<unknown>;
  closeMic?(): Promise<void>;
  /** Sound, mic and socket off at once (the student is leaving). */
  stopAll?(): void;
  /** Play a prefetched opening clip (hello, lesson, practice) at once; false when there is none. */
  playClip?(name: "hello" | "practice"): boolean;
  /** Open the live talk on a book topic the student tapped. */
  talkAbout?(about: Record<string, unknown>): void;
  /** Play a recorded reply (WAV or Ogg) through the app's one audio player. */
  playRecorded?(data: ArrayBuffer): Promise<void>;
}

const VoiceStateContext = createContext<VoiceState | null>(null);

export function useVoiceState(): VoiceState {
  const v = useContext(VoiceStateContext);
  if (!v) throw new Error("useVoiceState must be used inside a voice provider");
  return v;
}

export function VoiceStateProvider({ value, children }: { value: VoiceState; children: ReactNode }) {
  return <VoiceStateContext.Provider value={value}>{children}</VoiceStateContext.Provider>;
}

/**
 * PLACEHOLDER, UI work only. No audio, no network. The mic button cycles the orb through its
 * states so the screens can be built and screenshotted before the voice client merges.
 * `ready` is false, so screens offer typing where it matters.
 */
export function PlaceholderVoiceProvider({ children, keyNotSet = false }: { children: ReactNode; keyNotSet?: boolean }) {
  // ?orb=speaking starts the placeholder in that state (for screenshots of each state).
  const initial = (() => {
    const q = typeof location !== "undefined" ? new URLSearchParams(location.search).get("orb") : null;
    if (q === "hearing") return "listening";
    return ORB_STATES.includes(q as OrbState) ? (q as OrbState) : "idle";
  })();
  const [state, setState] = useState<OrbState>(initial);
  const idx = useRef(ORB_STATES.indexOf(initial));
  const hearingPreview = typeof location !== "undefined" && new URLSearchParams(location.search).get("orb") === "hearing";
  const advance = useCallback(() => {
    idx.current = (idx.current + 1) % ORB_STATES.length;
    setState(ORB_STATES[idx.current]);
  }, []);
  const value = useMemo<VoiceState>(
    () => ({
      state,
      partial: "",
      final: "",
      appCaption: "",
      level: state === "speaking" || state === "listening" || state === "teaching" ? 0.6 : 0,
      hearing: hearingPreview && state === "listening",
      keyNotSet,
      ready: false,
      error: null,
      start: advance,
      stop: () => {
        idx.current = 0;
        setState("idle");
      },
      interrupt: () => {
        idx.current = 0;
        setState("idle");
      },
    }),
    [state, keyNotSet, advance, hearingPreview],
  );
  return <VoiceStateProvider value={value}>{children}</VoiceStateProvider>;
}

/** Lets the dev gallery and tests force a state. */
export function FixedVoiceProvider({ state, children }: { state: OrbState; children: ReactNode }) {
  const value = useMemo<VoiceState>(
    () => ({
      state,
      partial: "",
      final: "",
      appCaption: "",
      level: 0.6,
      keyNotSet: false,
      ready: false,
      error: null,
      start() {},
      stop() {},
      interrupt() {},
    }),
    [state],
  );
  return <VoiceStateProvider value={value}>{children}</VoiceStateProvider>;
}
