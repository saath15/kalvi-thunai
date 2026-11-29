// Home: one card per subject (GET /api/progress/subjects, docs/api-home.md) with its colour and
// icon, a units-touched ring, the recent units (mini progress bar, Continue) or "Start here". A
// subject with no book on this server is a small muted tile whose action asks Thunai about
// it; it turns into a full card as soon as the server lists its units. Phones swipe sideways.
import { Link, useNavigate } from "react-router-dom";
import { ChevronRight, MessageCircle, Play } from "lucide-react";
import { GlassCard, Ring, Soon } from "@/components/glass";
import { SUBJECTS } from "@/components/visuals";
import { cn } from "@/components/ui/utils";
import { subjectColor } from "@/lib/charts";
import type { Load } from "@/lib/pages";
import type { SubjectProgress, SubjectUnit } from "@/lib/subjects";
import { aboutUnit, useTalkAbout } from "@/lib/talkAbout";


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

/** "3. Fluids". A Tamil-script title (the Tamil book's own units) is the book's own term. */
function UnitTitle({ u }: { u: SubjectUnit }) {
  const tamil = /[\u0B80-\u0BFF]/.test(u.title);
  return <>{u.unit_no}. {tamil ? <span className="ta" lang="ta" data-bilingual-term="">{u.title}</span> : u.title}</>;
}

function ReadyCard({ s, compact }: { s: SubjectProgress; compact?: boolean }) {
  const talkAbout = useTalkAbout();
  const meta = metaOf(s.subject);
  const Icon = meta.icon;
  const color = subjectColor(s.subject);
  // Compact (three or more subjects with a book): the newest unit only, so Home still fits.
  const units = (s.recent.length ? s.recent : s.start_here).slice(0, compact ? 1 : 3);
  // Same as tapping a topic in Books: the talk opens on it.
  const open = (u: SubjectUnit) => {
    talkAbout(aboutUnit(s.subject, u));
  };
  return (
    <section data-subject={s.subject} data-available="true" className={cn("flex h-full min-w-0 flex-col gap-2 rounded-[22px] border border-white/70 bg-gradient-to-br to-white p-3", TINT[s.subject] ?? TINT.science)}>
      <Link to={`/app/lessons?subject=${s.subject}`} className="flex items-center gap-2.5 rounded-2xl hover:bg-white/50" aria-label={`${meta.en}: ${s.units_touched ?? 0} of ${s.units_total} topics asked. Open ${meta.en} book`}>
        <Ring value={s.units_total ? (s.units_touched ?? 0) / s.units_total : 0} size={42} stroke={5} color={color} label={<Icon className="size-4" color={color} aria-hidden />} />
        <span className="min-w-0 flex-1">
          <b className="block text-[16px] text-ink">{meta.en}</b>
          <span className="block text-xs text-ink-2">{s.units_touched ?? 0} of {s.units_total} topics asked{s.class ? ` · Class ${s.class} book` : ""}</span>
        </span>
        <ChevronRight className="size-5 shrink-0 text-ink-2" aria-hidden />
      </Link>
      {units.length ? (
        <ul className="m-0 flex list-none flex-col gap-1 p-0">
          {units.map((u, i) => (
            // On short laptop screens (768 high) only the newest unit shows, so Home fits without scrolling.
            <li key={u.unit_no} className={cn(i > 0 && "short-hide")}>
              <button type="button" onClick={() => open(u)} data-unit={u.unit_no} className="flex min-h-11 w-full items-center gap-2.5 rounded-2xl bg-white/80 px-3 py-1 text-left hover:bg-white">
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-[14px] font-semibold text-ink"><UnitTitle u={u} /></span>
                  <MiniBar value={u.progress ?? 0} color={color} />
                </span>
                <span className="inline-flex shrink-0 items-center gap-1 text-[12px] font-semibold text-primary">
                  <Play className="size-3.5" aria-hidden />
                  {s.recent.length ? "Talk again" : "Explore"}
                </span>
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="m-0 text-sm text-ink-2">Pick a topic in Books to begin.</p>
      )}
    </section>
  );
}

/**
 * Four or five subjects with a book: one small tile each (ring, name, the newest unit on one line).
 * Tapping the tile continues that unit (or starts the first one); the chevron opens the subject's
 * lessons. Keeps Home on one laptop screen whatever the titles' length.
 */
function TileCard({ s }: { s: SubjectProgress }) {
  const nav = useNavigate();
  const talkAbout = useTalkAbout();
  const meta = metaOf(s.subject);
  const Icon = meta.icon;
  const color = subjectColor(s.subject);
  const u = s.recent[0] ?? s.start_here[0];
  const open = () => {
    if (!u) return nav(`/app/lessons?subject=${s.subject}`);
    talkAbout(aboutUnit(s.subject, u));
  };
  const verb = s.recent.length ? "Last asked" : "Explore";
  return (
    <section data-subject={s.subject} data-available="true" className={cn("flex h-full min-w-0 items-center gap-1 rounded-[20px] border border-white/70 bg-gradient-to-br to-white py-1.5 pl-2 pr-1", TINT[s.subject] ?? TINT.science)}>
      <button type="button" onClick={open} data-unit={u?.unit_no} className="flex min-h-12 min-w-0 flex-1 items-center gap-2 rounded-2xl text-left hover:bg-white/50" aria-label={u ? `${meta.en}: ${verb} ${u.unit_no}. ${u.title}` : `${meta.en} book`} title={u ? `${u.unit_no}. ${u.title}` : undefined}>
        <Ring value={s.units_total ? (s.units_touched ?? 0) / s.units_total : 0} size={36} stroke={4} color={color} label={<Icon className="size-4" color={color} aria-hidden />} />
        <span className="min-w-0 flex-1">
          <b className="block truncate text-[14px] text-ink">{meta.en}</b>
          {u ? (
            <span className="block truncate text-[12px] text-ink-2"><span className="font-semibold text-primary">{verb}:</span> <UnitTitle u={u} /></span>
          ) : (
            <span className="block truncate text-[12px] text-ink-2">{s.units_total} units</span>
          )}
        </span>
      </button>
      <Link to={`/app/lessons?subject=${s.subject}`} className="grid size-8 shrink-0 place-items-center rounded-full text-ink-2 hover:bg-white/60" aria-label={`Open ${meta.en} book`}>
        <ChevronRight className="size-4" aria-hidden />
      </Link>
    </section>
  );
}
function NoBookCard({ s }: { s: SubjectProgress }) {
  const meta = metaOf(s.subject);
  const Icon = meta.icon;
  return (
    // The whole tile is one real action: ask Thunai about this subject now. On a narrow tile (1024
    // laptops) the words shrink to "Ask"; the full label stays for screen readers.
    <Link
      to={`/app/doubt?subject=${s.subject}`}
      data-subject={s.subject}
      data-available="false"
      className="@container flex h-full min-w-0 flex-col gap-0.5 rounded-[20px] border border-dashed border-outline-variant bg-white/50 px-2.5 py-1.5 text-ink-2 hover:bg-white"
      aria-label={`Ask Thunai about ${meta.en}`}
    >
      <span className="flex min-w-0 items-center gap-1.5 px-0.5">
        <Icon className="size-5 shrink-0 opacity-70" aria-hidden />
        <b className="block min-w-0 truncate text-[14px] font-semibold" title={meta.en}>{meta.en}</b>
      </span>
      <span className="inline-flex min-h-7 items-center gap-1 px-0.5 text-[12px] font-semibold text-primary">
        <MessageCircle className="size-4 shrink-0" aria-hidden />
        <span className="@[8rem]:hidden">Ask</span>
        <span className="hidden @[8rem]:inline">Ask Thunai about it</span>
      </span>
    </Link>
  );
}

export function SubjectsCard({ subs }: { subs: Load<{ subjects: SubjectProgress[] }> }) {
  const list = subs.state === "ok" ? subs.data.subjects : [];
  const ready = list.filter((s) => s.available);
  const noBook = list.filter((s) => !s.available);
  const compact = ready.length > 2;
  const tiles = ready.length >= 4; // all five books: small tiles, three across
  return (
    <GlassCard title="Subjects" to="/app/lessons" action="All books">
      {subs.state === "loading" && <div className="h-28 animate-pulse rounded-2xl bg-surface-mid" />}
      {subs.state === "missing" && <Soon>Open Books to pick a topic.</Soon>}
      {subs.state === "error" && <Soon>{subs.message}</Soon>}
      {subs.state === "ok" && list.length === 0 && <Soon>Open Books to pick a topic.</Soon>}
      {subs.state === "ok" && list.length > 0 && (
        <div className={cn("no-scrollbar -mx-1 flex snap-x snap-mandatory gap-2.5 overflow-x-auto px-1 pb-1 md:mx-0 md:grid md:snap-none md:overflow-visible md:px-0 md:pb-0", tiles ? "md:grid-cols-2 md:gap-2 2xl:grid-cols-3" : "md:grid-cols-4")}>
          {ready.map((s) => (
            <div key={s.subject} className={cn("shrink-0 snap-start md:w-auto", tiles ? "w-[62%]" : "w-[82%]", !tiles && (ready.length === 1 ? "md:col-span-4" : "md:col-span-2"))}>
              {tiles ? <TileCard s={s} /> : <ReadyCard s={s} compact={compact} />}
            </div>
          ))}
          {noBook.map((s) => (
            <div key={s.subject} className="w-[46%] shrink-0 snap-start md:w-auto">
              <NoBookCard s={s} />
            </div>
          ))}
        </div>
      )}
    </GlassCard>
  );
}