// React hook over VoiceClient. Returns the shape the app's VoiceStateContext expects
// (state, partial, final, appCaption, level, keyNotSet, ready, start, stop, interrupt, error)
// plus extras (vadMode, lastBargeIn, latency, say, setMode, setProfile, client).
import { useCallback, useRef, useSyncExternalStore } from "react";
import { RawListener, VoiceClient, VoiceClientOptions, VoiceSnapshot } from "./client";
import type { Mode, Profile } from "./protocol";

export interface UseVoice extends VoiceSnapshot {
  start: (profile?: Profile, opts?: { keyterms?: string[]; mode?: Mode; heardHello?: boolean; topic?: Record<string, unknown> }) => void;
  stop: () => void;
  interrupt: () => void;
  say: (phrase: string, values?: Record<string, string>) => void;
  setMode: (mode: Mode) => void;
  setProfile: (profile: Profile) => void;
  /** Lesson mode: raw JSON frames, every server message, mic without start/stop. */
  send: (msg: { type: string } & Record<string, unknown>) => void;
  onMessage: (fn: RawListener) => () => void;
  openMic: () => Promise<boolean>;
  closeMic: () => Promise<void>;
  client: VoiceClient;
  /** Sound, mic and socket off at once (the student is leaving). */
  stopAll: () => void;
  /** Play a recorded reply through the one player. */
  playRecorded: (data: ArrayBuffer) => Promise<void>;
}

// One client (one socket) for the whole tab: StrictMode double effects and route remounts reuse it.
let shared: VoiceClient | null = null;
export function sharedVoiceClient(options?: VoiceClientOptions): VoiceClient {
  if (shared === null) shared = new VoiceClient(options);
  return shared;
}

export function useVoice(options?: VoiceClientOptions): UseVoice {
  const ref = useRef<VoiceClient | null>(null);
  if (ref.current === null) ref.current = sharedVoiceClient(options);
  const client = ref.current;
  const snap = useSyncExternalStore(client.subscribe, client.getSnapshot, client.getSnapshot);

  // No socket at mount: it opens on first use (Talk, a lesson), after sign-in and the 18+ check,
  // so a signed-out or unconfirmed visit never makes a refused handshake. Whether voice has a key
  // comes from /api/features. Nothing is torn down on unmount: leaving goes through stopAll().

  const start = useCallback<UseVoice["start"]>((profile, opts) => void client.start(profile, opts), [client]);
  const stop = useCallback(() => void client.stop(), [client]);
  const interrupt = useCallback(() => void client.interrupt(), [client]);
  const say = useCallback<UseVoice["say"]>((phrase, values) => client.say(phrase, values), [client]);
  const setMode = useCallback((mode: Mode) => client.setMode(mode), [client]);
  const setProfile = useCallback((profile: Profile) => client.setProfile(profile), [client]);

  const send = useCallback<UseVoice["send"]>((msg) => void client.send(msg), [client]);
  const onMessage = useCallback((fn: RawListener) => client.onMessage(fn), [client]);
  const openMic = useCallback(() => client.openMic(), [client]);
  const closeMic = useCallback(() => client.closeMic(), [client]);
  const stopAll = useCallback(() => client.stopAll(), [client]);
  const playRecorded = useCallback((data: ArrayBuffer) => client.playRecorded(data), [client]);

  return { ...snap, start, stop, interrupt, say, setMode, setProfile, send, onMessage, openMic, closeMic, stopAll, playRecorded, client };
}
