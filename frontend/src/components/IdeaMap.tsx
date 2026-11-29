// Idea map: one leaf per key idea. Covered = green, partly = amber, missing = grey.
// When an idea turns green a small leaf burst plays (skipped with reduced motion).
import { useEffect, useRef, useState } from "react";
import { motion, AnimatePresence, useReducedMotion } from "motion/react";
import { Leaf } from "lucide-react";
import { cn } from "@/components/ui/utils";

export type IdeaStatus = "covered" | "partly" | "missing";

export interface IdeaLeaf {
  id: string;
  en: string;
  ta?: string;
  status: IdeaStatus;
  page?: number | null;
}

const STYLE: Record<IdeaStatus, { bg: string; fg: string; label: string; labelTa: string }> = {
  covered: { bg: "linear-gradient(140deg,#56b356,#1f6b2b)", fg: "#ffffff", label: "Covered", labelTa: "சொன்னாய்" },
  partly: { bg: "linear-gradient(140deg,#f0a43a,#c77700)", fg: "#ffffff", label: "Partly", labelTa: "கொஞ்சம்" },
  missing: { bg: "#e5eae0", fg: "#424940", label: "Not yet", labelTa: "இன்னும் இல்லை" },
};

export function LeafBurst({ show }: { show: boolean }) {
  const reduce = useReducedMotion();
  if (reduce) return null;
  return (
    <AnimatePresence>
      {show && (
        <span className="pointer-events-none absolute inset-0" aria-hidden>
          {Array.from({ length: 7 }, (_, i) => {
            const a = (i / 7) * Math.PI * 2;
            return (
              <motion.span
                key={i}
                className="absolute left-1/2 top-1/2 text-[#3f8a2a]"
                initial={{ x: -8, y: -8, opacity: 1, scale: 0.4, rotate: 0 }}
                animate={{ x: Math.cos(a) * 42 - 8, y: Math.sin(a) * 42 - 8, opacity: 0, scale: 1, rotate: 120 }}
                exit={{ opacity: 0 }}
                transition={{ duration: 0.8, ease: [0.2, 0, 0, 1] }}
              >
                <Leaf className="size-4" fill="currentColor" />
              </motion.span>
            );
          })}
        </span>
      )}
    </AnimatePresence>
  );
}

function LeafItem({ idea, onSelect }: { idea: IdeaLeaf; onSelect?: (id: string) => void }) {
  const prev = useRef(idea.status);
  const [burst, setBurst] = useState(false);
  useEffect(() => {
    if (prev.current !== "covered" && idea.status === "covered") {
      setBurst(true);
      const t = setTimeout(() => setBurst(false), 900);
      prev.current = idea.status;
      return () => clearTimeout(t);
    }
    prev.current = idea.status;
  }, [idea.status]);
  const s = STYLE[idea.status];
  return (
    <li className="min-w-0">
      <button
        type="button"
        onClick={() => onSelect?.(idea.id)}
        className="flex min-h-14 w-full items-center gap-3 rounded-[20px] border border-outline-variant bg-white p-3 text-left"
        aria-label={`${idea.en}: ${s.label}`}
      >
        <span className="relative grid size-11 shrink-0 place-items-center rounded-2xl transition-[background] duration-500" style={{ background: s.bg, color: s.fg }}>
          <Leaf className="size-5" fill={idea.status === "missing" ? "none" : "currentColor"} />
          <LeafBurst show={burst} />
        </span>
        <span className="min-w-0 flex-1">
          <span className="block font-semibold">{idea.en}</span>
          {idea.ta && <span className="ta block text-[15px] text-ink-2" lang="ta">{idea.ta}</span>}
        </span>
        <span className={cn("shrink-0 rounded-full px-2.5 py-1 text-xs font-semibold", idea.status === "covered" ? "bg-primary-container text-on-primary-container" : idea.status === "partly" ? "bg-amber-container text-on-amber-container" : "bg-surface-mid text-ink-2")}>
          {s.label}
          {idea.page ? ` · p${idea.page}` : ""}
        </span>
      </button>
    </li>
  );
}

/** Props API for the brain phase: pass ideas with a status; statuses may change over time. */
export function IdeaMap({ ideas, onSelect, className }: { ideas: IdeaLeaf[]; onSelect?: (id: string) => void; className?: string }) {
  const covered = ideas.filter((i) => i.status === "covered").length;
  return (
    <div className={cn("flex flex-col gap-3", className)}>
      <div className="flex items-center gap-2 text-sm text-ink-2" aria-live="polite">
        <span className="flex gap-1" aria-hidden>
          {ideas.map((i) => (
            <span key={i.id} className="h-2 w-5 rounded-full transition-[background] duration-500" style={{ background: i.status === "covered" ? "#2e7d32" : i.status === "partly" ? "#c77700" : "#e5eae0" }} />
          ))}
        </span>
        <span>
          {covered} of {ideas.length} ideas green
        </span>
      </div>
      <ul className="m-0 flex list-none flex-col gap-2 p-0">
        {ideas.map((idea) => (
          <LeafItem key={idea.id} idea={idea} onSelect={onSelect} />
        ))}
      </ul>
    </div>
  );
}
