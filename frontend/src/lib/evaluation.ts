// Evaluation prototype state (KT_EVALUATION=1 on the server): the 18+ gate, the banner text and
// the demo family. Fetched once and shared; the server enforces every rule on its side too.
import { useEffect, useState } from "react";
import { request, type Me, type ProfileCard } from "@/lib/api";

export interface EvaluationStatus {
  enabled: boolean;
  adult_confirmed?: boolean;
  gate?: string;
  banner?: string;
}

let cached: Promise<EvaluationStatus> | null = null;
const listeners = new Set<(s: EvaluationStatus) => void>();

export function loadEvaluation(force = false): Promise<EvaluationStatus> {
  if (!cached || force) {
    cached = request<EvaluationStatus>("/api/evaluation").catch(() => ({ enabled: false }));
    void cached.then((s) => listeners.forEach((fn) => fn(s)));
  }
  return cached;
}

export function useEvaluation(): EvaluationStatus | null {
  const [status, setStatus] = useState<EvaluationStatus | null>(null);
  useEffect(() => {
    listeners.add(setStatus);
    void loadEvaluation().then(setStatus);
    return () => {
      listeners.delete(setStatus);
    };
  }, []);
  return status;
}

export const evaluationApi = {
  confirmAdult: async () => {
    await request<{ ok: boolean }>("/api/evaluation/adult", { method: "POST", body: { confirm: true } });
    return loadEvaluation(true);
  },
  demoFamily: () =>
    request<{ profiles: ProfileCard[]; parent_pin: string; sample_data: boolean }>("/api/evaluation/demo-family", {
      method: "POST",
      body: {},
    }),
  demoLogin: (profile_id: string | number) =>
    request<Me>("/api/evaluation/demo-login", { method: "POST", body: { profile_id } }),
};
