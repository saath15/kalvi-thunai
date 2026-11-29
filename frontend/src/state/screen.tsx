// What the student is looking at, reported to the voice server so "this question", "idha page" and
// "question number 3" mean something. Pages publish details with setScreenDetail(); the route and
// the open topic come from the address. Sent after 300 ms of quiet, only when it changed.
import { useEffect, useRef } from "react";
import { useLocation } from "react-router-dom";
import { useVoiceState } from "./voice";

export interface ScreenDetail {
  subject?: string;
  unit_no?: number;
  topic_id?: string;
  lesson_step?: string;
  page?: number;
  card_on_screen?: string;
  exercise?: { id?: string; part?: string; q_no?: number; text?: string; options?: string[]; selected?: string; attempts?: number } | null;
}

let detail: ScreenDetail = {};
const listeners = new Set<() => void>();

/** A page tells the assistant what is in front of the student (merged; pass null to clear a field). */
export function setScreenDetail(next: Partial<ScreenDetail>) {
  const merged: Record<string, unknown> = { ...detail, ...next };
  for (const k of Object.keys(merged)) if (merged[k] === null || merged[k] === undefined) delete merged[k];
  detail = merged as ScreenDetail;
  listeners.forEach((fn) => fn());
}

export function clearScreenDetail() {
  detail = {};
  listeners.forEach((fn) => fn());
}

export function ScreenReporter() {
  const loc = useLocation();
  const v = useVoiceState();
  const last = useRef("");
  const timer = useRef<number | undefined>(undefined);

  useEffect(() => {
    const report = () => {
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => {
        const topic = new URLSearchParams(loc.search).get("topic") || loc.pathname.match(/\/lesson\/([^/]+)/)?.[1] || undefined;
        const msg = { type: "screen", route: loc.pathname, ...(topic ? { topic_id: topic } : {}), ...detail };
        const key = JSON.stringify(msg);
        if (key === last.current) return;
        last.current = key;
        v.send?.(msg);
      }, 300);
    };
    report();
    listeners.add(report);
    return () => {
      listeners.delete(report);
      window.clearTimeout(timer.current);
    };
  }, [loc.pathname, loc.search, v]);

  // a page that was left no longer describes the screen
  useEffect(() => () => clearScreenDetail(), [loc.pathname]);
  return null;
}
