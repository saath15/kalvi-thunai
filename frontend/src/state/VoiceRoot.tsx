// Picks the voice provider. When the voice engine's hook (frontend/src/voice/useVoice.ts, owned
// by the voice workstream) is present in the build, RealVoiceProvider uses it. Otherwise the
// clearly named PlaceholderVoiceProvider runs (UI preview only, no audio).
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { TalkLanguage } from "@/lib/api";
import { useSession } from "./session";
import { PlaceholderVoiceProvider, VoiceStateProvider, type VoiceState } from "./voice";

type Profile = { display_name?: string; class?: number; medium?: "tamil" | "english"; talk_language?: TalkLanguage };
type UseVoice = () => Omit<VoiceState, "start" | "listenOnce"> & {
  start(profile?: Profile, opts?: { keyterms?: string[]; mode?: "answer" | "teach" | "talk"; heardHello?: boolean; topic?: Record<string, unknown> }): void;
  setProfile?(p: Profile): void;
};

const CLIP_NAMES = ["hello", "practice"] as const;

// Resolved at build time: an empty object when the voice module is not merged yet.
const voiceModules = import.meta.glob<{ useVoice?: UseVoice; default?: UseVoice }>("../voice/useVoice.ts", { eager: true });
const useVoiceHook: UseVoice | null = (() => {
  const m = Object.values(voiceModules)[0];
  return (m?.useVoice ?? m?.default ?? null) as UseVoice | null;
})();

export const HAS_REAL_VOICE = useVoiceHook !== null;

function RealVoiceProvider({ children, useVoice }: { children: ReactNode; useVoice: UseVoice }) {
  const v = useVoice();
  const { me, loading, missingKeys } = useSession();
  const profile = useMemo<Profile | undefined>(
    () => (me ? { display_name: me.display_name, class: me.class, medium: me.medium, talk_language: me.talk_language } : undefined),
    [me],
  );
  useEffect(() => {
    if (profile) v.setProfile?.(profile);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [profile]);

  // The socket belongs to whoever was signed in when it opened: drop it when that changes
  // (log in, log out, switch student), so the next use opens one for the current student.
  // undefined = not known yet (session still loading); null = signed out; else the student id.
  const signedInAs = useRef<string | number | null | undefined>(undefined);
  useEffect(() => {
    if (loading) return;
    const now = me?.id ?? null;
    if (signedInAs.current === now) return;
    const before = signedInAs.current;
    signedInAs.current = now;
    // Learning who is signed in at load is not a change of student: keep the socket.
    if (before === undefined) return;
    v.stopAll?.();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [me?.id, loading]);

  // Nothing keeps talking or listening once the student looks away: a hidden tab, a closed or
  // reloaded page. They tap to start again when they come back.
  const stopAll = v.stopAll;
  useEffect(() => {
    if (!stopAll) return;
    const hidden = () => {
      if (document.visibilityState === "hidden") stopAll();
    };
    window.addEventListener("pagehide", stopAll);
    window.addEventListener("beforeunload", stopAll);
    document.addEventListener("visibilitychange", hidden);
    return () => {
      window.removeEventListener("pagehide", stopAll);
      window.removeEventListener("beforeunload", stopAll);
      document.removeEventListener("visibilitychange", hidden);
    };
  }, [stopAll]);

  // listenOnce: start the mic, resolve with the next final transcript, then stop.
  const finalRef = useRef(v.final);
  const waiters = useRef<((t: string) => void)[]>([]);
  useEffect(() => {
    if (v.final && v.final !== finalRef.current) {
      const list = waiters.current;
      waiters.current = [];
      list.forEach((w) => w(v.final));
    }
    finalRef.current = v.final;
  }, [v.final]);

  // The mic button opens a conversation with Thunai; sign-up answers use listenOnce (answer mode).
  // "Connecting…" from the tap until the server's speech-to-text is ready (or fails).
  const [connecting, setConnecting] = useState(false);
  useEffect(() => v.onMessage?.((m) => { if (m.type === "stt.ready" || m.type === "error" || m.type === "stt.closed") setConnecting(false); }), [v.onMessage]); // eslint-disable-line react-hooks/exhaustive-deps
  const micOpen = (v as { listening?: boolean }).listening;
  useEffect(() => { if (v.state === "idle" && !micOpen) setConnecting(false); }, [v.state, micOpen]);
  // Opening lines (GET /api/clips/{hello,practice}) are fetched once after sign-in (again when
  // the talk language or the voice changes), so a start button plays one at the tap, before any round trip.
  // No clip (404 or 204) is skipped silently.
  const clips = useRef<Record<string, ArrayBuffer | null>>({});
  useEffect(() => {
    clips.current = {};
    if (!me) return;
    let live = true;
    for (const name of CLIP_NAMES) {
      fetch(`/api/clips/${name}?voice=${me.voice_name ?? ""}`, { credentials: "same-origin" })
        .then((r) => (r.ok && r.status !== 204 ? r.arrayBuffer() : null))
        .then((b) => { if (live) clips.current[name] = b && b.byteLength > 44 ? b : null; })
        .catch(() => undefined);
    }
    return () => { live = false; };
  }, [me?.id, me?.talk_language, me?.voice_name]); // eslint-disable-line react-hooks/exhaustive-deps
  const lastClip = useRef({ name: "", at: 0 });
  const playClip = useCallback((name: string): boolean => {
    const b = clips.current[name];
    if (!b || !v.playRecorded) return false;
    if (lastClip.current.name === name && Date.now() - lastClip.current.at < 3000) return true; // already sounding
    lastClip.current = { name, at: Date.now() };
    void v.playRecorded(b.slice(0)).catch(() => undefined);
    return true;
  }, [v]);  const start = useCallback(() => {
    if (!v.keyNotSet) setConnecting(true);
    const heardHello = !!profile && playClip("hello");
    v.start(profile, profile ? { mode: "talk", heardHello } : undefined);
  }, [v, profile, playClip]);
  const talkAbout = useCallback((about: Record<string, unknown>) => {
    if (v.keyNotSet) return;
    setConnecting(true);
    void v.start(profile, { mode: "talk", topic: about });
  }, [v, profile]);
  const listenOnce = useCallback(
    (opts?: { keyterms?: string[]; timeoutMs?: number }) =>
      new Promise<string>((resolve, reject) => {
        if (v.keyNotSet) return reject(new Error("key not set"));
        const timer = setTimeout(() => {
          waiters.current = waiters.current.filter((w) => w !== done);
          v.stop();
          resolve("");
        }, opts?.timeoutMs ?? 12000);
        const done = (t: string) => {
          clearTimeout(timer);
          v.stop();
          resolve(t);
        };
        waiters.current.push(done);
        v.start(profile, { keyterms: opts?.keyterms, mode: "answer" });
      }),
    [v, profile],
  );

  // Instant "hearing you": the client's speech-start flag when it has one, else the mic level,
  // held for 350 ms so the orb does not flicker between words. Never waits for a caption.
  const vadFlag = (v as { userSpeaking?: boolean }).userSpeaking;
  const loud = (v.state === "listening" || v.state === "teaching") && v.level >= 0.08;
  const lastLoud = useRef(0);
  const [held, setHeld] = useState(false);
  useEffect(() => {
    if (typeof vadFlag === "boolean") return;
    if (loud) {
      lastLoud.current = performance.now();
      setHeld(true);
      return;
    }
    const t = setTimeout(() => setHeld(performance.now() - lastLoud.current < 350), 360);
    return () => clearTimeout(t);
  }, [loud, vadFlag]);
  const hearing = (v.state === "listening" || v.state === "teaching") && (typeof vadFlag === "boolean" ? vadFlag : held);

  // "ready" = a real voice client is here (it connects on first use, see useVoice).
  const value: VoiceState = { ...v, playClip, ready: true, keyNotSet: v.keyNotSet || missingKeys.includes("Voice"), hearing, connecting, start, listenOnce, talkAbout };
  return <VoiceStateProvider value={value}>{children}</VoiceStateProvider>;
}

export function VoiceRoot({ children }: { children: ReactNode }) {
  const { missingKeys } = useSession();
  // Dev server only (stripped from the production build): ?orb=<state> shows that orb state with
  // the placeholder provider, for screenshots of every state.
  if (import.meta.env.DEV && new URLSearchParams(location.search).has("orb")) {
    return <PlaceholderVoiceProvider keyNotSet={false}>{children}</PlaceholderVoiceProvider>;
  }
  if (useVoiceHook) return <RealVoiceProvider useVoice={useVoiceHook}>{children}</RealVoiceProvider>;
  return <PlaceholderVoiceProvider keyNotSet={missingKeys.includes("Voice")}>{children}</PlaceholderVoiceProvider>;
}
