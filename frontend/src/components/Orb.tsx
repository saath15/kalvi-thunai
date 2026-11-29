import { cn } from "@/components/ui/utils";
import { useT } from "@/i18n";
import type { StringKey } from "@/i18n/en";
import type { OrbState } from "@/state/voice";

/** i18n key of the orb's state label. */
export const ORB_LABEL: Record<OrbState, StringKey> = {
  idle: "orb.idle",
  listening: "orb.listening",
  thinking: "orb.thinking",
  speaking: "orb.speaking",
  teaching: "orb.teaching",
};

const BAR_DELAYS = [0, 0.15, 0.3, 0.1, 0.25, 0.05, 0.2];

/** The hero: a soft glowing green orb with one look per voice state. */
export function Orb({ state, size = 140, level = 0, hearing = false, className }: { state: OrbState; size?: number; level?: number; hearing?: boolean; className?: string }) {
  const { t } = useT();
  const wrap = Math.round(size * 1.3);
  const lvl = Math.max(0, Math.min(1, level));
  return (
    <div
      className={cn("orb relative mx-auto grid place-items-center", className)}
      data-state={state}
      data-hearing={hearing ? "true" : undefined}
      style={{ width: wrap, height: wrap }}
      role="img"
      aria-label={t(hearing ? "orb.hearing" : ORB_LABEL[state])}
    >
      <span className="orb-ring" />
      <span className="orb-ring r2" />
      <span
        className="orb-core rounded-full"
        style={{ width: size, height: size, transform: hearing ? `scale(${1.03 + lvl * 0.09})` : state === "listening" ? `scale(${1 + lvl * 0.05})` : undefined }}
      />
      {state === "speaking" && (
        <span className="pointer-events-none absolute inset-0 grid place-items-center" aria-hidden>
          <span className="flex h-12 items-center gap-1.5">
            {BAR_DELAYS.map((d, i) => (
              <span key={i} className="wave-bar bg-white/90" style={{ height: 14 + ((i * 7) % 26), animationDelay: `${d}s`, background: "rgba(255,255,255,.92)" }} />
            ))}
          </span>
        </span>
      )}
    </div>
  );
}

/** Live mic-level waveform: bars follow the client's level meter, not the server. */
export function LevelWave({ level, active }: { level: number; active: boolean }) {
  const lvl = active ? Math.max(0.06, Math.min(1, level)) : 0.06;
  const shape = [0.45, 0.7, 0.9, 1, 0.9, 0.7, 0.45];
  return (
    <span className="flex h-7 items-center gap-1" aria-hidden>
      {shape.map((s, i) => (
        <span key={i} className="w-1.5 rounded-full bg-primary transition-[height] duration-100 ease-out" style={{ height: `${Math.max(4, Math.round(28 * s * lvl))}px`, opacity: active ? 1 : 0.35 }} />
      ))}
    </span>
  );
}

/** Soft "…" while speech has started but no caption has arrived yet. */
export function CaptionDots() {
  return (
    <span className="caption-dots inline-flex items-center gap-1.5 py-2" role="status" aria-label="Listening">
      <i />
      <i />
      <i />
    </span>
  );
}