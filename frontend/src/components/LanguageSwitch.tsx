// EN | தமிழ் | Tanglish, before sign-in (splash, intro, picker, sign-up). Stored in localStorage
// and carried into the new profile's talk language at sign-up. Each name is shown in its own
// language, so "தமிழ்" is a bilingual term even on an English screen.
import { cn } from "@/components/ui/utils";
import { getStoredDisplay, setStoredDisplay, useT, type Display } from "@/i18n";
import { useSyncExternalStore } from "react";

const OPTIONS: { id: Display; label: string; tamil?: boolean }[] = [
  { id: "en", label: "EN" },
  { id: "ta", label: "தமிழ்", tamil: true },
  { id: "tanglish", label: "Tanglish" },
];

let tick = 0;
const subs = new Set<() => void>();
function choose(d: Display) {
  setStoredDisplay(d);
  tick++;
  subs.forEach((f) => f());
}

export function LanguageSwitch({ className, light = false }: { className?: string; light?: boolean }) {
  const { t } = useT();
  useSyncExternalStore((f) => (subs.add(f), () => subs.delete(f)), () => tick);
  const current = getStoredDisplay();
  return (
    <div role="radiogroup" aria-label={t("lang.label")} data-language-switch className={cn("inline-flex gap-1 rounded-full p-1", light ? "bg-white/25" : "bg-surface-mid", className)}>
      {OPTIONS.map((o) => (
        <button
          key={o.id}
          type="button"
          role="radio"
          aria-checked={current === o.id}
          onClick={() => choose(o.id)}
          lang={o.tamil ? "ta" : "en"}
          data-bilingual-term={o.tamil ? "" : undefined}
          className={cn("min-h-10 rounded-full px-3.5 text-[14px] font-semibold", o.tamil && "ta", current === o.id ? "bg-white text-primary shadow-sm" : light ? "text-white" : "text-ink-2")}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}
