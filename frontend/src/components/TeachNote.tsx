// While the student teaches: "Thunai is listening". After: the points that came through, in their talk.
import { Check, Circle, Ear, Minus } from "lucide-react";
import { cn } from "@/components/ui/utils";
import { useT } from "@/i18n";
import type { TaughtPoint } from "@/chat/reducer";

const LOOK = { covered: ["teach.covered", Check, "text-primary"], partly: ["teach.partly", Minus, "text-amber"], missing: ["teach.missing", Circle, "text-ink-2"] } as const;

export function TeachNote({ topic, state, points }: { topic: string; state: "listening" | "done"; points: TaughtPoint[] }) {
  const { t } = useT();
  return (
    <li data-teach={state} role="status" className="w-full max-w-[640px] rounded-[22px] border-[1.5px] border-primary bg-primary-container px-4 py-3 text-on-primary-container">
      <p className="m-0 flex items-center gap-2 font-semibold">
        <Ear className="size-5 shrink-0" aria-hidden />
        <span>{state === "listening" ? t("teach.listening", { topic }) : t("teach.done", { topic })}</span>
      </p>
      {state === "done" && points.length > 0 && (
        <ul className="m-0 mt-2 flex list-none flex-col gap-1.5 p-0">
          {points.map((p) => {
            const [label, Icon, tone] = LOOK[p.status];
            return (
              <li key={p.point} className="flex items-start gap-2 rounded-2xl bg-white px-3 py-2 text-ink">
                <Icon className={cn("mt-0.5 size-4 shrink-0", tone)} aria-hidden />
                <span className="min-w-0 flex-1 text-[14px]">{p.point}</span>
                <span className={cn("shrink-0 text-[12px] font-semibold", tone)}>{t(label)}</span>
              </li>
            );
          })}
        </ul>
      )}
    </li>
  );
}
