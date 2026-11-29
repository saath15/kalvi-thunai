// Simple kid-readable charts drawn as inline SVG (no chart library): the week's minutes, ideas
// explained per subject, a strong / getting there / needs practice donut and the six-week growth
// line. Each has big labels on the marks, no gridlines, one plain sentence under it (also its
// aria-label), a "show as numbers" table and a friendly empty state. Motion respects the user's
// reduced-motion setting (MotionConfig in main.tsx).
import { useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { motion } from "motion/react";
import { BarChart3, Flame, Play, Table2 } from "lucide-react";
import { cn } from "@/components/ui/utils";
import { EmptyPicture } from "@/components/visuals";
import { ideasN, plural } from "@/lib/text";
import {
  BUCKETS, bucketLabel, growthIsEmpty, growthSentence, ideaRows, ideasIsEmpty, ideasSentence, masteryParts, masterySentence, masteryTotal, reviseBucket,
  subjectColor, subjectName, weekIsEmpty, weekLabel, weekSentence, type Bucket, type Charts, type Lang, type Mastery, type SubjectIdeas, type WeekGrowth,
} from "@/lib/charts";

const grow = { initial: { opacity: 0, y: 6 }, animate: { opacity: 1, y: 0 }, transition: { duration: 0.35 } };

/** `ask`: the sentence ends with this question, shown as a link (e.g. "Revise pannalaama?" to Revise). */
function Frame({ title, sentence, empty, emptyAction, extra, table, children, lang, interactive, ask }: { title: string; sentence: string; empty: boolean; emptyAction?: ReactNode; extra?: ReactNode; table: ReactNode; children: ReactNode; lang: Lang; interactive?: boolean; ask?: { text: string; to: string } | null }) {
  const [numbers, setNumbers] = useState(false);
  return (
    <figure data-chart={title} className="@container m-0 flex min-w-0 flex-col gap-1.5">
      <header className="flex items-center gap-1.5">
        <h3 className="min-w-0 flex-1 break-normal text-[14px] font-bold leading-tight">{title}</h3>
        {extra}
        {!empty && (
          <button type="button" onClick={() => setNumbers((x) => !x)} aria-pressed={numbers} aria-label={numbers ? "Show as chart" : "Show as numbers"} title={numbers ? "Show as chart" : "Show as numbers"} className="grid size-8 shrink-0 place-items-center rounded-full text-primary hover:bg-surface-mid">
            {numbers ? <BarChart3 className="size-4" aria-hidden /> : <Table2 className="size-4" aria-hidden />}
          </button>
        )}
      </header>
      {empty ? (
        <div data-chart-empty className="flex min-h-[84px] items-center gap-2 rounded-2xl bg-surface-low px-2.5 py-2">
          {/* The picture only where there is room for it beside the sentence (container query). */}
          <span className="hidden shrink-0 @[15rem]:block"><EmptyPicture size={48} /></span>
          <span className="flex min-w-0 flex-col items-start gap-1">
            <span className={cn("text-[13px] font-semibold leading-snug text-ink", lang === "tamil" && "ta")} lang={lang === "tamil" ? "ta" : undefined}>{sentence}</span>
            {emptyAction}
          </span>
        </div>
      ) : (
        <>
          {numbers ? table : <div role={interactive ? "group" : "img"} aria-label={sentence}>{children}</div>}
          <figcaption className={cn("text-[13px] leading-snug text-ink-2", lang === "tamil" && "ta")} lang={lang === "tamil" ? "ta" : undefined}>
            {ask ? (
              <>
                {sentence.slice(0, sentence.length - ask.text.length).trimEnd()}{" "}
                <Link to={ask.to} className="font-semibold text-primary underline underline-offset-2">{ask.text}</Link>
              </>
            ) : sentence}
          </figcaption>
        </>
      )}
    </figure>
  );
}

function NumTable({ head, rows }: { head: [string, string]; rows: [string, string | number][] }) {
  return (
    <table className="w-full border-collapse text-[13px]">
      <thead>
        <tr className="text-left text-ink-2"><th className="py-0.5 font-semibold">{head[0]}</th><th className="py-0.5 text-right font-semibold">{head[1]}</th></tr>
      </thead>
      <tbody>
        {rows.map(([a, b]) => <tr key={a} className="border-t border-outline-variant"><td className="py-0.5">{a}</td><td className="py-0.5 text-right tabular-nums">{b}</td></tr>)}
      </tbody>
    </table>
  );
}

const startLink = (
  <Link to="/app/lessons" className="inline-flex min-h-8 items-center gap-1 rounded-full bg-primary px-3 text-[12px] font-semibold text-white">
    <Play className="size-3.5" aria-hidden />
    Ask about a topic
  </Link>
);

/** "My week": 7 bars, oldest first, today highlighted, the streak flame above. */
export function WeekChart({ c, lang }: { c: Pick<Charts, "week" | "week_minutes_total" | "last_week_minutes" | "streak">; lang: Lang }) {
  const days = (c.week ?? []).slice(-7);
  const max = Math.max(1, ...days.map((d) => d.minutes || 0));
  const W = 230, H = 104, base = 84, top = 18, slot = W / Math.max(1, days.length), bw = Math.min(26, slot * 0.66);
  const sentence = weekSentence(c, lang);
  return (
    <Frame
      lang={lang}
      title="My week"
      sentence={sentence}
      empty={weekIsEmpty(c)}
      emptyAction={startLink}
      extra={<span className="inline-flex items-center gap-1 rounded-full bg-amber-container px-2 py-0.5 text-[12px] font-bold text-on-amber-container" title={`${plural(c.streak || 0, "day")} in a row`}><Flame className="size-3.5" aria-hidden />{c.streak || 0}<span className="hidden @[13rem]:inline"> day streak</span><span className="sr-only @[13rem]:hidden"> day streak</span></span>}
      table={
        <table className="w-full table-fixed border-collapse text-center text-[13px]">
          <caption className="sr-only">Minutes studied each day</caption>
          <thead>
            <tr className="text-ink-2">{days.map((d) => <th key={d.date} scope="col" className={cn("py-0.5 font-semibold", d.is_today && "text-primary")}>{d.is_today ? <abbr title={`${d.day} (today)`} className="underline decoration-2 underline-offset-2">{d.day}</abbr> : d.day}</th>)}</tr>
          </thead>
          <tbody>
            <tr className="border-t border-outline-variant">{days.map((d) => <td key={d.date} className="py-1 font-bold tabular-nums">{d.minutes || 0}</td>)}</tr>
          </tbody>
        </table>
      }
    >
      <svg viewBox={`0 0 ${W} ${H}`} className="block h-auto w-full" aria-hidden>
        <motion.g {...grow}>
          {days.map((d, i) => {
            const v = d.minutes || 0;
            const h = v ? Math.max(6, ((base - top) * v) / max) : 3;
            const x = i * slot + (slot - bw) / 2;
            const inside = h >= 22;
            return (
              <g key={d.date}>
                <rect x={x} y={base - h} width={bw} height={h} rx={6} fill={d.is_today ? "#2e7d32" : v ? "#8fcf8c" : "#e5eae0"} />
                {v > 0 && <text x={x + bw / 2} y={inside ? base - h + 16 : base - h - 4} textAnchor="middle" fontSize="14" fontWeight="700" fill={inside && d.is_today ? "#ffffff" : "#1b3a1d"}>{v}</text>}
                <text x={x + bw / 2} y={H - 3} textAnchor="middle" fontSize="12" fontWeight={d.is_today ? 800 : 600} fill={d.is_today ? "#1f6b2b" : "#5b6657"}>{d.is_today ? "Today" : d.day}</text>
              </g>
            );
          })}
        </motion.g>
      </svg>
    </Frame>
  );
}

/** "Ideas I can explain": one horizontal bar per subject with a book, explained of total. */
export function IdeasChart({ subjects, lang }: { subjects: SubjectIdeas[]; lang: Lang }) {
  const rows = ideaRows(subjects).slice(0, 5);
  const sentence = ideasSentence(subjects, lang);
  return (
    <Frame
      lang={lang}
      title="Ideas I can explain"
      sentence={sentence}
      empty={ideasIsEmpty(subjects)}
      table={<NumTable head={["Subject", "Explained"]} rows={rows.map((s) => [subjectName(s.subject), `${s.explained} of ${s.total}`])} />}
    >
      <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
        {rows.map((s) => {
          const share = s.total ? Math.min(1, s.explained / s.total) : 0;
          const fill = Math.max(share > 0 ? 12 : 0, 200 * share);
          const inside = share >= 0.6; // white on the colour when the bar is long, else dark with a light halo
          return (
            <li key={s.subject} className="flex flex-col gap-0.5">
              <span className="text-[13px] font-semibold">{subjectName(s.subject)}</span>
              {/* The bar stretches (preserveAspectRatio none); the label is HTML on top so it never distorts. */}
              <span className="relative block h-8">
                <svg viewBox="0 0 200 30" preserveAspectRatio="none" className="absolute inset-0 block size-full" aria-hidden>
                  <rect x={0} y={0} width={200} height={30} rx={8} fill="#eef1ea" />
                  <motion.g {...grow}>
                    <rect x={0} y={0} width={fill} height={30} rx={8} fill={subjectColor(s.subject)} />
                  </motion.g>
                </svg>
                <span className={cn("absolute inset-y-0 left-2.5 flex items-center text-[15px] font-bold tabular-nums", inside ? "text-white" : "halo text-ink")}>{`${s.explained} of ${s.total}`}</span>
              </span>
            </li>
          );
        })}
      </ul>
    </Frame>
  );
}

function arc(cx: number, cy: number, r: number, a0: number, a1: number) {
  const p = (a: number) => [cx + r * Math.cos(a), cy + r * Math.sin(a)];
  const [x0, y0] = p(a0), [x1, y1] = p(a1);
  return `M ${x0} ${y0} A ${r} ${r} 0 ${a1 - a0 > Math.PI ? 1 : 0} 1 ${x1} ${y1}`;
}

/** "Strong and needs practice": a small donut; each slice (and its legend row) opens Revise for that bucket. */
export const reviseHref = (b: Bucket) => `/app/revise?bucket=${b}`;

export function MasteryDonut({ m, lang }: { m: Mastery; lang: Lang }) {
  const nav = useNavigate();
  const total = masteryTotal(m);
  const sentence = masterySentence(m, lang);
  const parts = masteryParts(m, lang);
  const weakest = reviseBucket(m);
  const slices = BUCKETS.map((b) => ({ ...b, v: Math.max(0, m?.[b.id] || 0) })).filter((b) => b.v > 0);
  const R = 42, S = 18, C = 56;
  let a = -Math.PI / 2;
  // SVG links: a real href (keyboard and middle-click work), routed in-app on a plain click.
  const go = (b: Bucket) => (e: { preventDefault: () => void }) => { e.preventDefault(); nav(reviseHref(b)); };
  return (
    <Frame
      lang={lang}
      interactive
      title="Strong and needs practice"
      sentence={sentence}
      ask={parts.ask && weakest ? { text: parts.ask, to: reviseHref(weakest) } : null}
      empty={total === 0}
      table={<NumTable head={["How well", "Ideas"]} rows={BUCKETS.map((b) => [bucketLabel(b.id, "english"), m?.[b.id] || 0])} />}
    >
      <div className="flex items-center gap-2">
        <svg viewBox="0 0 112 112" className="mx-auto block size-[84px] shrink-0 @[14rem]:mx-0 @[14rem]:size-[92px]">
          <motion.g {...grow}>
            {slices.map((s) => {
              const a0 = a, a1 = a + (2 * Math.PI * s.v) / total;
              a = a1;
              const mid = (a0 + a1) / 2;
              const whole = slices.length === 1;
              return (
                <a key={s.id} href={reviseHref(s.id)} onClick={go(s.id)} aria-label={`${bucketLabel(s.id, "english")}: ${ideasN(s.v)}. Revise them`}>
                  {whole ? <circle cx={C} cy={C} r={R} fill="none" stroke={s.color} strokeWidth={S} /> : <path d={arc(C, C, R, a0 + 0.03, a1 - 0.03)} fill="none" stroke={s.color} strokeWidth={S} />}
                  {(whole || a1 - a0 > 0.5) && <text x={C + R * Math.cos(whole ? -Math.PI / 2 : mid)} y={C + R * Math.sin(whole ? -Math.PI / 2 : mid) + 5} textAnchor="middle" fontSize="13" fontWeight="800" fill="#ffffff">{s.v}</text>}
                </a>
              );
            })}
          </motion.g>
          <text x={C} y={C + 4} textAnchor="middle" fontSize="20" fontWeight="800" fill="#1b2a1c" aria-hidden>{total}</text>
          <text x={C} y={C + 20} textAnchor="middle" fontSize="11" fontWeight="600" fill="#5b6657" aria-hidden>{total === 1 ? "idea" : "ideas"}</text>
        </svg>
        {/* Narrow (1024 laptops): no legend; the slices carry their numbers and open Revise, the sentence names them. */}
        <ul className="m-0 hidden min-w-0 flex-1 list-none flex-col gap-0.5 p-0 @[14rem]:flex">
          {BUCKETS.map((b) => (
            <li key={b.id}>
              <Link to={reviseHref(b.id)} className="flex min-h-8 w-full items-center gap-1 rounded-xl px-1 text-left text-[12px] hover:bg-surface-mid @[14rem]:gap-1.5 @[14rem]:px-1.5 @[14rem]:text-[13px]" aria-label={`${bucketLabel(b.id, "english")}: ${ideasN(m?.[b.id] || 0)}. Revise them`}>
                <svg viewBox="0 0 10 10" className="size-3 shrink-0" aria-hidden><circle cx={5} cy={5} r={5} fill={b.color} /></svg>
                <span className={cn("min-w-0 flex-1 font-semibold leading-tight", lang === "tamil" && "ta")}>{bucketLabel(b.id, lang)}</span>
                <b className="tabular-nums">{m?.[b.id] || 0}</b>
              </Link>
            </li>
          ))}
        </ul>
      </div>
    </Frame>
  );
}

/** Ideas explained per week over the last six weeks (oldest first) as a simple line. */
export function GrowthLine({ weekly, lang }: { weekly: WeekGrowth[]; lang: Lang }) {
  const w = (weekly ?? []).slice(-6);
  const max = Math.max(1, ...w.map((x) => x.explained || 0));
  const W = 320, H = 150, base = 116, top = 26, pad = 36;
  const step = w.length > 1 ? (W - pad * 2) / (w.length - 1) : 0;
  const pts = w.map((x, i) => [pad + i * step, base - ((base - top) * (x.explained || 0)) / max] as const);
  const sentence = growthSentence(w, lang);
  return (
    <Frame
      lang={lang}
      title="Ideas explained each week"
      sentence={sentence}
      empty={growthIsEmpty(w)}
      emptyAction={startLink}
      table={<NumTable head={["Week of", "Ideas"]} rows={w.map((x) => [weekLabel(x.week_start), x.explained || 0])} />}
    >
      <svg viewBox={`0 0 ${W} ${H}`} className="block h-auto w-full max-w-[460px]" aria-hidden>
        <motion.g {...grow}>
          <polyline points={pts.map((p) => p.join(",")).join(" ")} fill="none" stroke="#2e7d32" strokeWidth={4} strokeLinejoin="round" strokeLinecap="round" />
          {pts.map(([x, y], i) => (
            <g key={w[i].week_start}>
              <circle cx={x} cy={y} r={i === pts.length - 1 ? 7 : 5} fill={i === pts.length - 1 ? "#2e7d32" : "#8fcf8c"} stroke="#ffffff" strokeWidth={2} />
              <text x={x} y={y - 11} textAnchor="middle" fontSize="14" fontWeight="700" fill="#1b3a1d">{w[i].explained || 0}</text>
              <text x={x} y={H - 8} textAnchor="middle" fontSize="12" fontWeight={i === pts.length - 1 ? 800 : 600} fill="#5b6657">{i === pts.length - 1 ? "This week" : weekLabel(w[i].week_start)}</text>
            </g>
          ))}
        </motion.g>
      </svg>
    </Frame>
  );
}
