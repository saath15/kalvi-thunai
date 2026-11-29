// Home: one card per subject (GET /api/progress/subjects, docs/api-home.md) with its colour and
// icon, a units-touched ring, the recent units (mini progress bar, Continue) or "Start here", and
// muted "coming soon" cards for subjects without a book. Phones swipe sideways through them.
import { Link, useNavigate } from "react-router-dom";
import { ChevronRight, MessageCircle, Play } from "lucide-react";
import { GlassCard, Ring, Soon } from "@/components/glass";
import { SUBJECTS } from "@/components/visuals";
import { cn } from "@/components/ui/utils";
import { request } from "@/lib/api";
import { subjectColor } from "@/lib/charts";
import { useLoad } from "@/lib/hooks";
import { useVoiceState } from "@/state/voice";

export interface SubjectUnit { unit_no: number; title: string; page?: number | null; topic_id?: string | null; progress?: number | null; last_opened?: number | null }
export interface SubjectProgress { subject: string; available: boolean; class?: number; units_total: number; units_touched?: number; recent: SubjectUnit[]; start_here: SubjectUnit[] }

export const subjectsApi = { list: () => request<{ subjects: SubjectProgress[] }>("/api/progress/subjects") };

const TINT: Record<string, string> = {
  science: "from-[#e3f6df]",
  maths: "from-[#ddeff5]",
  social: "from-[#fdeedb]",
  english: "from-[#ebe5f7]",
  tamil: "from-[#f8e3ec]",
};

const metaOf = (id: string) => SUBJECTS.find((x) => x.id === id) ?? { id, en: id, ta: "", icon: SUBJECTS[0].icon, ready: false };

/** Mini progress bar as SVG (no inline styles under the strict CSP). */
function MiniBar({ value, color }: { value: number; color: string }) {
  const v = Math.max(0, Math.min(1, Number.isFinite(value) ? value : 0));
  return (
    <svg viewBox="0 0 100 6" preserveAspectRatio="none" className="mt-1 block h-1.5 w-full" aria-hidden>
      <rect x={0} y={0} width={100} height={6} rx={3} fill="#e5eae0" />
      {v > 0 && <rect x={0} y={0} width={Math.max(4, v * 100)} height={6} rx={3} fill={color} />}
    </svg>
  );
}

function ReadyCard({ s }: { s: SubjectProgress }) {
  const nav = useNavigate();
  const voice = useVoiceState();
  const meta = metaOf(s.subject);
  const Icon = meta.icon;
  const color = subjectColor(s.subject);
  const units = (s.recent.length ? s.recent : s.start_here).slice(0, 3);
  // Same as tapping a topic in Lessons: the opening line plays at the tap, then the lesson opens.
  const open = (u: SubjectUnit) => {
    if (u.topic_id) {
      voice.playClip?.("lesson");
      nav(`/app/lesson?topic=${encodeURIComponent(u.topic_id)}`);
    } else nav(`/app/lessons?subject=${s.subject}&chapter=${u.unit_no}`);
  };
  return (
    <section data-subject={s.subject} data-available="true" className={cn("flex h-full min-w-0 flex-col gap-2 rounded-[22px] border border-white/70 bg-gradient-to-br to-white p-3", TINT[s.subject] ?? TINT.science)}>
      <Link to={`/app/lessons?subject=${s.subject}`} className="flex items-center gap-2.5 rounded-2xl hover:bg-white/50" aria-label={`${meta.en}: ${s.units_touched ?? 0} of ${s.units_total} units started. Open ${meta.en} lessons`}>
        <Ring value={s.units_total ? (s.units_touched ?? 0) / s.units_total : 0} size={42} stroke={5} color={color} label={<Icon className="size-4" color={color} aria-hidden />} />
        <span className="min-w-0 flex-1">
          <b className="block text-[16px] text-ink">{meta.en}</b>
          <span className="block text-xs text-ink-2">{s.units_touched ?? 0} of {s.units_total} units started{s.class ? ` · Class ${s.class} book` : ""}</span>
        </span>
        <ChevronRight className="size-5 shrink-0 text-ink-2" aria-hidden />
      </Link>
      {units.length ? (
        <ul className="m-0 flex list-none flex-col gap-1 p-0">
          {units.map((u) => (
            <li key={u.unit_no}>
              <button type="button" onClick={() => open(u)} className="flex min-h-11 w-full items-center gap-2.5 rounded-2xl bg-white/80 px-3 py-1 text-left hover:bg-white">
                <span className="min-w-0 flex-1">
                  <span className="line-clamp-1 block text-[14px] font-semibold text-ink">{u.unit_no}. {u.title}</span>
                  <MiniBar value={u.progress ?? 0} color={color} />
                </span>
                <span className="inline-flex shrink-0 items-center gap-1 text-[12px] font-semibold text-primary">
                  <Play className="size-3.5" aria-hidden />
                  {s.recent.length ? "Continue" : "Start here"}
                </span>
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="m-0 text-sm text-ink-2">Pick a unit in Lessons to begin.</p>
      )}
    </section>
  );
}

function SoonCard({ s }: { s: SubjectProgress }) {
  const meta = metaOf(s.subject);
  const Icon = meta.icon;
  return (
    <div data-subject={s.subject} data-available="false" className="flex h-full min-w-0 flex-col gap-0.5 rounded-[20px] border border-dashed border-outline-variant bg-white/50 px-2.5 py-1.5 text-ink-2">
      <span className="flex min-w-0 items-center gap-2 px-0.5">
        <Icon className="size-5 shrink-0 opacity-70" aria-hidden />
        <span className="min-w-0">
          <b className="block truncate text-[14px] font-semibold" title={meta.en}>{meta.en}</b>
          <span className="block text-[11px] leading-tight">Coming soon</span>
        </span>
      </span>
      <Link to="/app/talk" className="inline-flex min-h-8 items-center gap-1 self-start rounded-full px-1 text-[12px] font-semibold leading-tight text-primary hover:bg-surface-mid" aria-label={`Ask Thunai about ${meta.en} anyway`}>
        <MessageCircle className="size-4" aria-hidden />
        Ask Thunai anyway
      </Link>
    </div>
  );
}

export function SubjectsCard() {
  const subs = useLoad(() => subjectsApi.list(), []);
  const list = subs.state === "ok" ? subs.data.subjects : [];
  const ready = list.filter((s) => s.available);
  const later = list.filter((s) => !s.available);
  return (
    <GlassCard title="Subjects" to="/app/lessons" action="All lessons">
      {subs.state === "loading" && <div className="h-28 animate-pulse rounded-2xl bg-surface-mid" />}
      {subs.state === "missing" && <Soon>Subjects are not available on this server yet.</Soon>}
      {subs.state === "error" && <Soon>{subs.message}</Soon>}
      {subs.state === "ok" && list.length === 0 && <Soon>No subjects for your class yet.</Soon>}
      {subs.state === "ok" && list.length > 0 && (
        <div className="no-scrollbar -mx-1 flex snap-x snap-mandatory gap-2.5 overflow-x-auto px-1 pb-1 md:mx-0 md:grid md:snap-none md:grid-cols-4 md:overflow-visible md:px-0 md:pb-0">
          {ready.map((s) => (
            <div key={s.subject} className={cn("w-[82%] shrink-0 snap-start md:w-auto", ready.length === 1 ? "md:col-span-4" : "md:col-span-2")}>
              <ReadyCard s={s} />
            </div>
          ))}
          {later.map((s) => (
            <div key={s.subject} className="w-[46%] shrink-0 snap-start md:w-auto">
              <SoonCard s={s} />
            </div>
          ))}
        </div>
      )}
    </GlassCard>
  );
}
