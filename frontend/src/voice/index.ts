// Public entry for the browser voice client. React users: import { useVoice } from "./voice/useVoice".
// This index stays React-free so it also loads in plain pages (voice-harness.html).
export { VoiceClient } from "./client";
export type { VoiceClientOptions, VoiceSnapshot, BargeInOptions, BargeInRecord, RawListener } from "./client";
export { VoiceSocket, defaultSocketUrl } from "./socket";
export { MicCapture, MIC_CONSTRAINTS } from "./capture";
export { PcmPlayer } from "./player";
export { RmsVad, createSileroVad } from "./vad";
export type { VadMode } from "./vad";
export * from "./protocol";
