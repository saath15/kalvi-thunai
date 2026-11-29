// Typed messages of the /ws voice protocol. Source of truth: docs/ws-protocol.md.

export type OrbState = "idle" | "listening" | "thinking" | "speaking" | "teaching";
export type Mode = "answer" | "teach" | "talk"; // talk: open conversation
export type VadEdge = "speech_start" | "speech_end";

/** Student context for spoken lines. Every field is optional; unknown fields are dropped. */
export interface Profile {
  display_name?: string;
  class?: number;
  medium?: "tamil" | "english";
  talk_language?: "tamil" | "tanglish" | "english";
}

// ---- browser to server ------------------------------------------------------------------------
export type ClientMessage =
  | { type: "ping" }
  | { type: "start"; keyterms?: string[]; mode?: Mode; profile?: Profile }
  | { type: "stop" }
  | { type: "profile"; profile: Profile }
  | { type: "mode"; mode: Mode }
  | { type: "vad"; event: VadEdge; t?: number }
  | { type: "say"; phrase: string; values?: Record<string, string> }
  | { type: "barge_in"; id: string | null; stop_ms?: number }
  | { type: "playback"; event: "ended" | "stopped"; id: string | null };

// ---- server to browser ------------------------------------------------------------------------
export interface Hello {
  type: "hello";
  phase: string;
  demo_mode: boolean;
  keys: { sarvam: boolean; gemini: boolean };
  voice: { stt: boolean; tts: boolean; phrases: number };
}
export interface Caption {
  type: "caption";
  kind: "partial" | "final" | "app";
  text: string;
  utterance?: number;
  transcript?: string; // final only: the whole transcript so far
  phrase?: string | null; // app only
  id?: string; // app only
}
export interface TtsStart {
  type: "tts.start";
  id: string;
  seq: number;
  last: boolean;
  sample_rate: number;
  text: string;
  cached: boolean;
}
export interface TtsEnd {
  type: "tts.end";
  id: string;
  seq: number;
  last: boolean;
  ok: boolean;
  first_audio_ms?: number | null;
  total_ms?: number;
  audio_ms?: number;
}
export interface ServerError {
  type: "error";
  feature?: "stt" | "tts";
  code: string;
  detail?: string;
  fatal?: boolean;
}

export type ServerMessage =
  | Hello
  | Caption
  | TtsStart
  | TtsEnd
  | ServerError
  | { type: "pong" }
  | { type: "stats"; frames: number; bytes: number }
  | { type: "profile"; profile: Profile }
  | { type: "stt.ready"; reconnected: boolean }
  | { type: "stt.reconnecting"; detail?: string }
  | { type: "session.ended" }
  | { type: "stt.closed" }
  | { type: "vad"; source: "stt"; event: VadEdge; utterance: number }
  | { type: "tts.stopped"; id: string | null; reason: "barge_in" | "replaced" }
  | { type: "orb"; state: OrbState };

export function parseServerMessage(text: string): ServerMessage | null {
  try {
    const msg = JSON.parse(text);
    return msg && typeof msg === "object" && typeof msg.type === "string" ? (msg as ServerMessage) : null;
  } catch {
    return null;
  }
}
