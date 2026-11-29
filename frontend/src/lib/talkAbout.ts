// Tapping a book topic opens Talk on it and starts talking about it (it is a tap, so audio may play).
import { useNavigate } from "react-router-dom";
import { useVoiceState } from "@/state/voice";

export type About = { topic_id: string } | { subject: string; unit_no: number };

export const aboutPath = (a: About) =>
  "topic_id" in a ? `/app/talk?topic=${encodeURIComponent(a.topic_id)}` : `/app/talk?subject=${encodeURIComponent(a.subject)}&unit=${a.unit_no}`;

/** A topic id when the server gave one, else the subject's unit. */
export const aboutUnit = (subject: string, unit: { unit_no: number; topic_id?: string | null }): About =>
  unit.topic_id ? { topic_id: unit.topic_id } : { subject, unit_no: unit.unit_no };

export function useTalkAbout() {
  const nav = useNavigate();
  const voice = useVoiceState();
  return (about: About) => {
    voice.talkAbout?.(about);
    nav(aboutPath(about));
  };
}
