// Small visual pieces: Thunai's face (a swirling green orb), unit icons matched by keyword,
// subject tiles, a 7-day activity strip, a growing plant for the idea map, confetti and a
// friendly empty-state picture. Real data only; everything respects reduced motion.
import { useEffect, useState } from "react";
import { Atom, Beaker, BookOpenText, Bug, Calculator, Cpu, Languages, Droplets, Flame, FlaskConical, Globe2, Heart, Leaf, Magnet, Microscope, Mountain, Orbit, Ruler, Sprout, Sun, Thermometer, Waves, Wind, Zap, type LucideIcon } from "lucide-react";
import { cn } from "@/components/ui/utils";
import type { OrbState } from "@/state/voice";

/** Thunai's face: a swirling green gradient orb. Listening scales with the mic level. */
export function ThunaiFace({ state = "idle", level = 0, hearing = false, size = 40, className }: { state?: OrbState; level?: number; hearing?: boolean; size?: number; className?: string }) {
  const lvl = Math.max(0, Math.min(1, level));
  const scale = state === "listening" || state === "teaching" || hearing ? 1 + lvl * 0.12 : 1;
  return (
    <span className={cn("thunai-face relative inline-grid shrink-0 place-items-center", className)} data-state={state} data-hearing={hearing ? "true" : undefined} style={{ width: size, height: size }} aria-hidden>
      <span className="thunai-swirl absolute inset-0 rounded-full" style={{ transform: `scale(${scale})` }} />
      <span className="thunai-glint absolute rounded-full" />
    </span>
  );
}

const UNIT_ICONS: [RegExp, LucideIcon][] = [
  [/light|optic|mirror|lens/i, Sun],
  [/sound|wave|music/i, Waves],
  [/fluid|liquid|water|pressure/i, Droplets],
  [/electric|current|charge|circuit/i, Zap],
  [/magnet/i, Magnet],
  [/cell|tissue|microbe|organism/i, Microscope],
  [/plant|crop|photosynth|agricultur|forest/i, Sprout],
  [/heat|temperature|thermal/i, Thermometer],
  [/measure|unit/i, Ruler],
  [/motion|force|speed|laws/i, Wind],
  [/universe|space|star|planet|nasa|astronom/i, Orbit],
  [/atom|molecule|matter|element|structure/i, Atom],
  [/acid|base|salt|chemical|reaction|bond|carbon|compound|chemistry/i, FlaskConical],
  [/animal|kingdom|bird|insect/i, Bug],
  [/health|disease|nutrition|organ|body|blood/i, Heart],
  [/environment|pollution|ecosystem|earth|soil|rock/i, Mountain],
  [/computer|program|office|libreoffice|scratch|internet/i, Cpu],
  [/combustion|flame|fire/i, Flame],
  [/metal|material|polymer|fibre|fiber/i, Beaker],
  [/map|globe|weather|climate/i, Globe2],
];

/** A lucide icon for a unit, matched by keyword in its title (Leaf when nothing matches). */
export function unitIcon(title: string | null | undefined): LucideIcon {
  for (const [re, icon] of UNIT_ICONS) if (re.test(title ?? "")) return icon;
  return Leaf;
}

const TILE = ["bg-[#dff5dc] text-[#1f6b2b]", "bg-[#d9f2ee] text-[#1e6b60]", "bg-[#e6f4d2] text-[#3f6b12]", "bg-[#dcefe9] text-[#24585a]", "bg-[#fff1d6] text-[#7a4a00]"];

export function UnitTile({ title, index = 0, size = 40, className }: { title?: string | null; index?: number; size?: number; className?: string }) {
  const Icon = unitIcon(title);
  return (
    <span className={cn("grid shrink-0 place-items-center rounded-2xl", TILE[index % TILE.length], className)} style={{ width: size, height: size }} aria-hidden>
      <Icon className="size-[55%]" strokeWidth={2.2} />
    </span>
  );
}

export const SUBJECTS: { id: string; en: string; ta: string; icon: LucideIcon; ready: boolean }[] = [
  { id: "science", en: "Science", ta: "அறிவியல்", icon: Microscope, ready: true },
  { id: "maths", en: "Maths", ta: "கணிதம்", icon: Calculator, ready: false },
  { id: "social", en: "Social Science", ta: "சமூக அறிவியல்", icon: Globe2, ready: false },
  { id: "english", en: "English", ta: "ஆங்கிலம்", icon: BookOpenText, ready: false },
  { id: "tamil", en: "Tamil", ta: "தமிழ்", icon: Languages, ready: false },
];

/** Last 7 days of study, oldest first: a filled dot for a day with any study. */
export function ActivityStrip({ days }: { days: { date: string; minutes: number }[] }) {
  return (
    <ol className="m-0 flex list-none items-end gap-1.5 p-0" aria-label="Last 7 days">
      {days.map((d) => {
        const on = d.minutes > 0;
        const label = new Date(`${d.date}T00:00:00`).toLocaleDateString("en-IN", { weekday: "narrow" });
        return (
          <li key={d.date} className="flex flex-col items-center gap-0.5" title={`${d.date}: ${d.minutes} min`}>
            <span className={cn("block size-5 rounded-full border-2", on ? "border-white bg-white/90" : "border-white/50 bg-transparent")} />
            <span className="text-[10px] font-semibold opacity-90">{label}</span>
            <span className="sr-only">{on ? `${d.minutes} minutes` : "no study"}</span>
          </li>
        );
      })}
    </ol>
  );
}

/** The idea map as a plant: one leaf per idea, green when explained, amber partly, grey not yet. */
export function IdeaPlant({ statuses, size = 120 }: { statuses: ("covered" | "partly" | "missing")[]; size?: number }) {
  const n = Math.max(1, statuses.length);
  const colour = (s: string) => (s === "covered" ? "#2e7d32" : s === "partly" ? "#c77700" : "#c2c9bd");
  return (
    <svg width={size} height={size} viewBox="0 0 120 120" role="img" aria-label={`${statuses.filter((s) => s === "covered").length} of ${statuses.length} ideas green`}>
      <path d="M60 112 C60 90 60 60 60 22" stroke="#3f8a43" strokeWidth="4" fill="none" strokeLinecap="round" />
      <ellipse cx="60" cy="112" rx="26" ry="6" fill="#d5e8cf" />
      {statuses.map((s, i) => {
        const y = 100 - (i * 78) / n;
        const left = i % 2 === 0;
        const d = left ? `M60 ${y} C44 ${y - 4} 34 ${y - 16} 30 ${y - 22} C44 ${y - 22} 56 ${y - 14} 60 ${y}` : `M60 ${y} C76 ${y - 4} 86 ${y - 16} 90 ${y - 22} C76 ${y - 22} 64 ${y - 14} 60 ${y}`;
        return <path key={i} d={d} fill={colour(s)} />;
      })}
    </svg>
  );
}

/** A short burst of confetti (skipped with reduced motion). */
export function Confetti({ show }: { show: boolean }) {
  const [on, setOn] = useState(false);
  useEffect(() => {
    if (!show) return;
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
    setOn(true);
    const t = setTimeout(() => setOn(false), 1600);
    return () => clearTimeout(t);
  }, [show]);
  if (!on) return null;
  return (
    <div className="pointer-events-none fixed inset-0 z-50 overflow-hidden" aria-hidden>
      {Array.from({ length: 24 }, (_, i) => (
        <span key={i} className={cn("confetti", `confetti-${i % 6}`)} style={{ left: `${(i * 37) % 100}%`, animationDelay: `${(i % 8) * 60}ms` }} />
      ))}
    </div>
  );
}

/** Friendly inline-SVG picture for empty states: a sprout in a pot. */
export function EmptyPicture({ size = 96 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 96 96" aria-hidden>
      <circle cx="48" cy="48" r="44" fill="#eef8ea" />
      <path d="M48 70 V44" stroke="#2e7d32" strokeWidth="4" strokeLinecap="round" />
      <path d="M48 52 C38 50 32 42 32 34 C42 34 48 42 48 52" fill="#6cc46a" />
      <path d="M48 46 C58 44 64 36 64 28 C54 28 48 36 48 46" fill="#2e7d32" />
      <path d="M34 66 H62 L58 82 H38 Z" fill="#c77700" opacity="0.85" />
    </svg>
  );
}
