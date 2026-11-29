// Light "glass" cards for the overview bento and the student pages, plus a small progress ring.
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { ChevronRight, type LucideIcon } from "lucide-react";
import { cn } from "@/components/ui/utils";

export function GlassCard({ title, icon: Icon, to, action, className, children }: { title?: string; icon?: LucideIcon; to?: string; action?: string; className?: string; children: ReactNode }) {
  return (
    <section data-card className={cn("flex min-h-0 min-w-0 flex-col gap-2 rounded-[24px] border border-white/70 bg-white/75 p-4 shadow-soft backdrop-blur-md", className)}>
      {title && (
        <header className="flex shrink-0 items-center gap-2">
          {Icon && <Icon className="size-[18px] shrink-0 text-primary" aria-hidden />}
          <h2 className="min-w-0 flex-1 truncate text-[15px] font-bold">{title}</h2>
          {to && (
            <Link to={to} className="inline-flex min-h-8 shrink-0 items-center gap-0.5 rounded-full px-2 text-[13px] font-semibold text-primary hover:bg-surface-mid">
              {action ?? "Open"}
              <ChevronRight className="size-4" aria-hidden />
            </Link>
          )}
        </header>
      )}
      {children}
    </section>
  );
}

/** Progress ring (0..1). Pure SVG, no inline styles. */
export function Ring({ value, size = 56, stroke = 6, label, className, color = "#2e7d32" }: { value: number; size?: number; stroke?: number; label?: ReactNode; className?: string; color?: string }) {
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const v = Math.max(0, Math.min(1, Number.isFinite(value) ? value : 0));
  return (
    <span className={cn("relative inline-grid shrink-0 place-items-center", className)} role="img" aria-label={`${Math.round(v * 100)} percent`}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="#e5eae0" strokeWidth={stroke} />
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={color} strokeWidth={stroke} strokeLinecap="round" strokeDasharray={`${c * v} ${c}`} transform={`rotate(-90 ${size / 2} ${size / 2})`} />
      </svg>
      {label != null && <span className="absolute inset-0 grid place-items-center text-[12px] font-bold tabular-nums">{label}</span>}
    </span>
  );
}

export function Soon({ children }: { children: ReactNode }) {
  return <p className="m-0 rounded-2xl bg-surface-low px-3 py-2 text-[13px] text-ink-2">{children}</p>;
}

/** Soft green blobs behind the bento (decorative). */
export function Blobs() {
  return (
    <div className="pointer-events-none fixed inset-0 -z-10 overflow-hidden" aria-hidden>
      <span className="absolute -left-24 top-10 size-[420px] rounded-full bg-[#c9f4c3] opacity-50 blur-3xl" />
      <span className="absolute right-[-120px] top-[30%] size-[460px] rounded-full bg-[#bcebef] opacity-40 blur-3xl" />
      <span className="absolute bottom-[-140px] left-[30%] size-[420px] rounded-full bg-[#d5e8cf] opacity-60 blur-3xl" />
    </div>
  );
}
