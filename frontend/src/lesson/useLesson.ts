// Typed lesson client over the voice socket (useVoice: send, onMessage, openMic, closeMic).
// During a lesson the server opens and closes STT and speaks every line; the browser keeps the
// mic, VAD and barge-in running and sends lesson.* controls.
import { useCallback, useEffect, useReducer, useRef } from "react";
import { useSession } from "@/state/session";
import { useVoiceState } from "@/state/voice";
import { initialLesson, lessonReducer, type IdeaState, type TopicCard } from "./reducer";

export function useLesson() {
  const voice = useVoiceState();
  const { me } = useSession();
  const [state, dispatch] = useReducer(lessonReducer, initialLesson);
  const running = useRef(false);
  const available = typeof voice.send === "function" && typeof voice.onMessage === "function";

  useEffect(() => {
    if (!voice.onMessage) return;
    return voice.onMessage((m) => {
      if (typeof m.type !== "string") return;
      if (m.type.startsWith("lesson.") || m.type === "error") dispatch(m);
      if (m.type === "lesson.done" || m.type === "lesson.error") running.current = false;
    });
  }, [voice.onMessage]); // eslint-disable-line react-hooks/exhaustive-deps

  const profile = me ? { display_name: me.display_name, class: me.class, medium: me.medium, talk_language: me.talk_language } : undefined;

  const start = useCallback(
    async (opts: { topic?: TopicCard | null; ideas?: IdeaState[]; topicId?: string; request?: string; revisitId?: number } = {}) => {
      if (!voice.send) return;
      dispatch({ type: "local.start", topic: opts.topic ?? null, ideas: opts.ideas ?? [] });
      running.current = true;
      await voice.openMic?.(); // from a tap: unlocks audio (cached clips play even without a key)
      const msg: { type: string } & Record<string, unknown> = { type: "lesson.start", mode: "teach", profile };
      if (opts.topicId) msg.topic_id = opts.topicId;
      if (opts.request) msg.request = opts.request;
      if (opts.revisitId != null) msg.revisit_id = opts.revisitId;
      voice.send(msg);
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [voice.send, voice.openMic, me?.id],
  );

  const control = useCallback((action: string, extra: Record<string, unknown> = {}) => voice.send?.({ type: `lesson.${action}`, ...extra }), [voice.send]);

  const stop = useCallback(async () => {
    if (running.current) control("stop");
    running.current = false;
    await voice.closeMic?.();
  }, [control, voice.closeMic]); // eslint-disable-line react-hooks/exhaustive-deps

  // Leaving the screen ends the lesson: no more sound, the mic closes, the socket closes.
  useEffect(
    () => () => {
      if (running.current) voice.send?.({ type: "lesson.stop" });
      running.current = false;
      if (voice.stopAll) voice.stopAll();
      else void voice.closeMic?.();
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [],
  );

  return {
    state,
    available,
    start,
    stop,
    pick: (topicId: string) => control("pick", { topic_id: topicId }),
    confirm: (yes: boolean) => control("confirm", { yes }),
    resume: () => control("resume"),
    retry: () => control("retry"),
    simpler: () => control("simpler"),
    turnEnd: () => control("turn_end"),
    repeat: () => control("repeat"),
    skip: () => control("skip"),
    /** Jump to a step (proposed control; see docs/ws-protocol.md "Tap paths"). */
    goto: (step: "teach" | "check") => control("goto", { step }),
    clearNotice: () => dispatch({ type: "local.clearNotice" }),
  };
}
