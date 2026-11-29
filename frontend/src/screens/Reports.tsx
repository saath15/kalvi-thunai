// Reports (docs/api-reports.md): the student's own report for a week, month or all time, the
// spoken summary text, a print view for "Download PDF" (the browser's Save as PDF), and the
// parent view of every child behind the parent PIN. Encouraging words only, never a ranking.
import { useState } from "react";
import { BarChart3, BookOpen, Download, Lightbulb, Lock, RefreshCw, Users } from "lucide-react";
import { IdeasChart, MasteryDonut, WeekChart } from "@/components/charts";
import { GlassCard, Ring, Soon } from "@/components/glass";
import { chartsApi, langOf } from "@/lib/charts";
import { ParentGate } from "@/components/ParentGate";
import { Button } from "@/components/ui/button";
import { cn } from "@/components/ui/utils";
import { request } from "@/lib/api";
import { useLoad } from "@/lib/hooks";
import { reportsApi, type Report } from "@/lib/progress";
import { useT } from "@/i18n";
import { useSession } from "@/state/session";
import { friendlyError } from "@/lib/errors";

type Period = "week" | "month" | "all";
interface FullReport extends Report {
  weakest?: { idea_id: string; idea_en?: string; idea_ta?: string; topic_title_en?: string; page?: number | null; label?: { en: string; ta?: string } }[];
  tips?: { id: string; en: string; ta?: string }[];
}

function ReportBody({ r }: { r: FullReport }) {
  const { d, pick } = useT();
  const total = r.ideas.covered + r.ideas.partly + r.ideas.missing;
  return (
    <div className="flex min-w-0 flex-col gap-3">
      <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
        {[[Math.round(r.minutes), "minutes"], [r.sessions, "sessions"], [r.ideas.covered, "ideas explained"], [r.streak_days, "day streak"]].map(([v, l]) => (
          <div key={String(l)} className="rounded-[18px] border border-outline-variant bg-white px-3 py-2">
            <b className="block text-[22px] tabular-nums">{v}</b>
            <span className="text-xs text-ink-2">{l}</span>
          </div>
        ))}
      </div>
      <div className="grid min-w-0 grid-cols-1 items-start gap-3 lg:grid-cols-2">
        <GlassCard title="Ideas" icon={BarChart3}>
          <div className="flex items-center gap-3">
            <Ring value={total ? r.ideas.covered / total : 0} label={`${r.ideas.covered}/${total}`} />
            <p className="m-0 text-sm text-ink-2">{total ? `${r.ideas.covered} explained, ${r.ideas.partly} partly, ${r.ideas.missing} to practise.` : "No ideas practised in this period yet."}</p>
          </div>
        </GlassCard>
        <GlassCard title="Needs a little more practice" icon={Lightbulb}>
          {r.weakest && r.weakest.length ? (
            <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
              {r.weakest.map((w) => (
                <li key={w.idea_id} className="text-[14px]">
                  <span className={cn("block", d === "ta" && "ta")}>{pick(w.idea_en, w.idea_ta)}</span>
                  <span className="text-xs text-ink-2">{w.topic_title_en}{w.page ? ` · page ${w.page}` : ""}{w.label ? ` · ${w.label.en}` : ""}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="m-0 text-sm text-ink-2">Nothing yet.</p>
          )}
        </GlassCard>
        <GlassCard title="Next topics" icon={BookOpen}>
          {r.next_topics.length ? (
            <ul className="m-0 flex list-none flex-col gap-1 p-0 text-[14px]">{r.next_topics.map((t) => <li key={t.topic_id} className={cn(d === "ta" && "ta")}>{pick(t.title_en, t.title_ta)}{t.page ? ` · p${t.page}` : ""}</li>)}</ul>
          ) : (
            <p className="m-0 text-sm text-ink-2">Nothing planned yet.</p>
          )}
        </GlassCard>
        <GlassCard title="Tips" icon={Lightbulb}>
          {r.tips && r.tips.length ? (
            <ul className="m-0 flex list-none flex-col gap-1.5 p-0 text-[14px]">{r.tips.map((t) => <li key={t.id}>{d !== "en" && t.ta && <span className="ta block" lang="ta">{t.ta}</span>}<span className={cn(d !== "en" && "text-ink-2")}>{t.en}</span></li>)}</ul>
          ) : (
            <p className="m-0 text-sm text-ink-2">Tips appear after a few talks.</p>
          )}
        </GlassCard>
      </div>
    </div>
  );
}

function ParentReports({ period }: { period: Period }) {
  const fam = useLoad(() => request<{ children: { profile: { id: number; display_name: string; class: number }; report: FullReport }[] }>(`/api/family/reports?period=${period}`), [period]);
  if (fam.state === "loading") return <div className="h-32 animate-pulse rounded-[24px] bg-surface-mid" />;
  if (fam.state !== "ok") return <Soon>{fam.state === "error" ? fam.message : friendlyError("generic")}</Soon>;
  return (
    <div className="flex flex-col gap-4">
      {fam.data.children.map((c) => (
        <section key={c.profile.id} className="flex flex-col gap-2">
          <h3 className="text-[17px] font-bold">{c.profile.display_name} · Class {c.profile.class}</h3>
          <ReportBody r={c.report} />
        </section>
      ))}
      {fam.data.children.length === 0 && <p className="m-0 text-ink-2">No children in this family yet.</p>}
    </div>
  );
}

export function Reports() {
  const { me } = useSession();
  const [period, setPeriod] = useState<Period>("week");
  const [parent, setParent] = useState(false);
  const rep = useLoad(() => reportsApi.me(period) as Promise<FullReport>, [period, me?.id]);
  const summary = useLoad(() => request<{ text: string }>(`/api/reports/me/summary-text?period=${period}`), [period, me?.id]);
  // The same three charts as Home (this week, whatever the period picker says).
  const charts = useLoad(() => chartsApi.get(), [me?.id]);
  const lang = langOf(me?.talk_language);
  return (
    <>
      <div className="flex shrink-0 flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-end">
        <div className="min-w-0 sm:flex-1">
          <h1 className="text-2xl font-bold">{me ? `${me.display_name.split(" ")[0]}'s report` : "Report"}</h1>
          <p className="m-0 mt-0.5 text-sm text-ink-2">What was practised and what to work on next</p>
        </div>
        <div role="radiogroup" aria-label="Period" className="no-scrollbar flex max-w-full gap-1 self-start overflow-x-auto rounded-full bg-surface-mid p-1 sm:self-auto">
          {(["week", "month", "all"] as Period[]).map((p) => (
            <button key={p} type="button" role="radio" aria-checked={period === p} onClick={() => setPeriod(p)} className={cn("min-h-10 shrink-0 rounded-full px-3.5 text-[13px] font-semibold", period === p ? "bg-white text-primary shadow-sm" : "text-ink-2")}>
              {p === "week" ? "This week" : p === "month" ? "This month" : "All time"}
            </button>
          ))}
        </div>
      </div>
      {summary.state === "ok" && summary.data.text && (
        <p className="ta m-0 shrink-0 rounded-[20px] bg-primary-container px-4 py-3 text-[17px] text-on-primary-container" lang="ta">{summary.data.text}</p>
      )}
      {charts.state === "ok" && (
        <GlassCard title="At a glance" icon={BarChart3}>
          <div className="grid min-w-0 grid-cols-1 gap-4 md:grid-cols-3">
            <WeekChart c={charts.data} lang={lang} />
            <IdeasChart subjects={charts.data.subjects} lang={lang} />
            <MasteryDonut m={charts.data.mastery} lang={lang} />
          </div>
        </GlassCard>
      )}
      {rep.state === "loading" ? (
        <div className="h-40 animate-pulse rounded-[24px] bg-surface-mid" />
      ) : rep.state === "ok" ? (
        <ReportBody r={rep.data} />
      ) : (
        <Soon>{rep.state === "error" ? rep.message : friendlyError("generic")}</Soon>
      )}
      <div className="flex shrink-0 flex-wrap gap-2">
        <Button asChild variant="tonal">
          <a href={`/report/print?period=${period}`} target="_blank" rel="noopener noreferrer"><Download />Download PDF</a>
        </Button>
        <Button variant="outline" onClick={() => setParent((x) => !x)} aria-expanded={parent}>
          {parent ? <Lock /> : <Users />}
          Parent view
        </Button>
        <Button variant="ghost" onClick={() => { rep.reload(); summary.reload(); }}><RefreshCw />Refresh</Button>
      </div>
      {parent && (
        <ParentGate what="every child's report">
          <ParentReports period={period} />
        </ParentGate>
      )}
    </>
  );
}
