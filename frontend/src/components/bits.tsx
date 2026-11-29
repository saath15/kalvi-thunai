// Small shared pieces: avatar tile, brand mark, hint chip, empty state, key banner, particles.
import type { ReactNode } from "react";
import { Mic, KeyRound, type LucideIcon } from "lucide-react";
import { useDisplay } from "@/i18n";
import { avatarById } from "@/lib/avatars";
import { EmptyPicture } from "@/components/visuals";
import { cn } from "@/components/ui/utils";

export function AvatarTile({ avatar, name, size = 48, radius, className }: { avatar?: string | null; name?: string; size?: number; radius?: number; className?: string }) {
  const def = avatarById(avatar);
  const Icon = def?.icon;
  return (
    <span
      className={cn("grid shrink-0 place-items-center font-bold text-white", className)}
      style={{ width: size, height: size, borderRadius: radius ?? Math.round(size * 0.32), background: def?.gradient ?? "linear-gradient(140deg,#56b356,#1f6b2b)" }}
      aria-hidden
    >
      {Icon ? <Icon style={{ width: size * 0.5, height: size * 0.5 }} strokeWidth={2.2} /> : <span style={{ fontSize: size * 0.4 }}>{(name || "?").trim().charAt(0).toUpperCase()}</span>}
    </span>
  );
}

export function BrandMark({ size = 30 }: { size?: number }) {
  return (
    <span
      aria-hidden
      className="inline-block shrink-0 rounded-full"
      style={{ width: size, height: size, background: "radial-gradient(circle at 35% 30%,#fff,#6cc46a 55%,#2e7d32)" }}
    />
  );
}

export function Brand({ className }: { className?: string }) {
  return (
    <div className={cn("flex items-center gap-2.5 font-bold text-ink", className)}>
      <BrandMark />
      <span>Kalvi Thunai</span>
    </div>
  );
}

/** "Sollu: ..." chip of what can be said. Lives inside the orb panel, never over content. */
export function HintChip({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <span className={cn("inline-flex max-w-full items-center gap-1.5 rounded-full bg-tertiary-container px-3 py-1.5 text-[13px] font-medium text-on-tertiary-container", className)}>
      <Mic className="size-4 shrink-0" aria-hidden />
      <span className="min-w-0 truncate">{children}</span>
    </span>
  );
}

export function GradientTile({ icon: Icon, gradient, size = 48 }: { icon: LucideIcon; gradient: string; size?: number }) {
  return (
    <span className="grid shrink-0 place-items-center rounded-2xl text-white shadow-sm" style={{ width: size, height: size, background: gradient }} aria-hidden>
      <Icon className="size-6" strokeWidth={2.2} />
    </span>
  );
}

export const G = {
  g1: "linear-gradient(140deg,#56b356,#1f6b2b)",
  g2: "linear-gradient(140deg,#6fc7b3,#2e7d6b)",
  g3: "linear-gradient(140deg,#9bd37a,#3f8a2a)",
  g4: "linear-gradient(140deg,#7cc4a0,#386569)",
  amber: "linear-gradient(140deg,#f0a43a,#c77700)",
};

/** Honest empty state: says what is missing and when it comes. No fake content. */
export function EmptyState({ icon, gradient = G.g1, title, titleTa, children, action }: { icon: LucideIcon; gradient?: string; title: string; titleTa?: string; children?: ReactNode; action?: ReactNode }) {
  // The Tamil line only for a Tamil display language: English and Tanglish show no Tamil script.
  if (useDisplay() !== "ta") titleTa = undefined;
  return (
    <div className="flex shrink-0 flex-col items-center gap-3 rounded-[28px] border border-outline-variant bg-white px-5 py-8 text-center shadow-soft">
      <span className="relative">
        <EmptyPicture size={88} />
        <span className="absolute -bottom-1 -right-1"><GradientTile icon={icon} gradient={gradient} size={34} /></span>
      </span>
      {titleTa && <p className="ta m-0 text-lg font-semibold text-primary" lang="ta">{titleTa}</p>}
      <h2 className="text-xl font-bold">{title}</h2>
      {children && <div className="max-w-[46ch] text-[15px] text-ink-2">{children}</div>}
      {action}
    </div>
  );
}

export function KeyBanner({ missing, demo }: { missing: string[]; demo: boolean }) {
  if (!missing.length) return null;
  return (
    <div role="status" className="flex shrink-0 items-start gap-3 rounded-[20px] bg-amber-container px-4 py-3 text-[14px] text-on-amber-container">
      <KeyRound className="mt-0.5 size-5 shrink-0" aria-hidden />
      <p className="m-0">
        <b>Key not set: {missing.join(", ")}.</b> Features that need it are off. Demo mode is {demo ? "on" : "off"}.
      </p>
    </div>
  );
}

const PARTICLES = [
  { left: "20%", bottom: "30%", delay: "0s" },
  { left: "70%", bottom: "24%", delay: "1s" },
  { left: "42%", bottom: "18%", delay: "2s" },
  { left: "84%", bottom: "40%", delay: ".5s" },
  { left: "10%", bottom: "50%", delay: "1.6s" },
  { left: "58%", bottom: "46%", delay: "2.6s" },
];

export function Particles() {
  return (
    <div className="pointer-events-none absolute inset-0 overflow-hidden" aria-hidden>
      {PARTICLES.map((p, i) => (
        <i key={i} className="particle" style={{ left: p.left, bottom: p.bottom, animationDelay: p.delay }} />
      ))}
    </div>
  );
}
