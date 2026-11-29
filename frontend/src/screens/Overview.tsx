// Home overview: light glass cards in two columns. Fits one 1366x768 laptop screen without page
// scroll; stacks on phones. Left: greeting and the subjects grid. Right: Continue, Today, three
// simple charts (docs/api-home.md) and one-line links to Coach, History, Notes and Reports.
// Real data only; anything without a route yet says "coming soon".
import { Link, useNavigate } from "react-router-dom";
import { BarChart3, CalendarCheck2, GraduationCap, History as HistoryIcon, MessageCircle, NotebookPen, PencilLine, Play, RefreshCw, Target } from "lucide-react";
import { IdeasChart, MasteryDonut, WeekChart } from "@/components/charts";
import { Blobs, GlassCard, Ring, Soon } from "@/components/glass";
import { cn } from "@/components/ui/utils";
import { api } from "@/lib/api";
import { chartsApi, langOf } from "@/lib/charts";
import { useLoad } from "@/lib/hooks";
import { KIND_LABEL, pagesApi, dayLabel, todoTitle } from "@/lib/pages";
import { SubjectsCard } from "@/components/SubjectsCard";
import { reportsApi } from "@/lib/progress";
import { ideasN, levelOf, plural, titleIn } from "@/lib/text";
import { loadTopics } from "@/lib/topics";
import { useSession } from "@/state/session";
import { useVoiceState } from "@/state/voice";

export default function Overview() {
  const nav = useNavigate();
  const { me } = useSession();
  const voice = useVoiceState();
  const report = useLoad(() => reportsApi.me("week"), [me?.id]);
  const topics = useLoad(() => loadTopics(api.topics, me?.class, me?.medium), [me?.class, me?.medium]);
  const history = useLoad(() => pagesApi.history(3), [me?.id]);
  const todos = useLoad(() => pagesApi.todos(1), [me?.id]);
  const coach = useLoad(() => pagesApi.coach(), [me?.id]);
  const notes = useLoad(() => pagesApi.notes("", 3), [me?.id]);
  const charts = useLoad(() => chartsApi.get(), [me?.id]);
  const lang = langOf(me?.talk_language);

  const r = report.state === "ok" ? report.data : null;
  // One source for "ideas explained": the charts route (ideas strong in mastery), so the hero and
  // the "Ideas I can explain" chart always agree.
  const explained = charts.state === "ok" ? charts.data.subjects.reduce((s, x) => s + (x.explained || 0), 0) : 0;
  const { level } = levelOf(explained);
  const contTitle = r?.next_topics?.[0] ? titleIn(r.next_topics[0], me?.medium) : null;
  const first = me?.display_name?.split(" ")[0];
  const today = new Date().toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" });
  const cont = r?.next_topics?.[0] ?? null;

  // Today's list: the to-dos API when it exists, else the real due revisits.
  const todoItems = todos.state === "ok" ? todos.data.items.filter((t) => !t.due || t.due <= todos.data.today) : null;
  const revisits = r?.due_revisits ?? [];
  const listTotal = todoItems ? todoItems.length : revisits.length;
  const listDone = todoItems ? todoItems.filter((t) => t.done).length : 0;

  // One line each for the smaller pages, from their real data.
  const lastSession = history.state === "ok" ? history.data.sessions[0] : undefined;
  const more: [string, string, typeof Target, string][] = [
    ["/app/coach", "Study Coach", Target, coach.state === "ok" && coach.data.next_test ? `${coach.data.next_test.title} in ${plural(coach.data.next_test.days_left, "day")}` : coach.state === "missing" ? "Test planner coming soon" : "No test added yet"],
    ["/app/history", "History", HistoryIcon, lastSession ? `${lastSession.title || lastSession.summary || KIND_LABEL[lastSession.kind]?.en || lastSession.kind} · ${dayLabel(lastSession.started_at)}` : "Sessions show here"],
    ["/app/notes", "Notes", NotebookPen, notes.state === "ok" && notes.data.notes.length ? notes.data.notes[0].title : "Save an answer card"],
    ["/app/reports", "Reports", GraduationCap, r && r.sessions > 0 ? `${plural(r.sessions, "session")} this week` : "After your first lesson"],
  ];

  return (
    <div className="relative grid min-w-0 grid-cols-1 items-start gap-3 xl:grid-cols-2">
      <Blobs />
      <div className="flex min-w-0 flex-col gap-3">

      <section data-card className="flex min-w-0 flex-col gap-1.5 rounded-[24px] bg-gradient-to-br from-primary to-[#3f8a43] p-4 text-white shadow-soft">
        <p className="m-0 text-[13px] text-[#dff5dc]">{today}</p>
        <h1 className="text-[24px] font-bold leading-tight">Vanakkam{first ? ` ${first}` : ""}! <span className="ta text-[15px] font-medium text-[#e9fbe6]" lang="ta">இன்னைக்கு என்ன படிக்கலாம்?</span></h1>
        <div className="mt-1 flex flex-wrap items-center gap-2 text-[13px] font-semibold">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-white/20 py-0.5 pl-0.5 pr-2.5"><Ring value={(explained % 10) / 10} size={26} stroke={3} label={<span className="text-[10px] text-white">{level}</span>} />Level {level} · {ideasN(explained)} explained</span>
          {me && <span className="inline-flex items-center gap-1 rounded-full bg-white/20 px-2.5 py-1">Class {me.class}</span>}
          {me?.sample && <span className="inline-flex items-center gap-1 rounded-full bg-[#fff4d6] px-2.5 py-1 font-semibold text-[#5c4300]">Sample data: fictional student</span>}
        </div>

        <nav aria-label="Quick actions" className="mt-1 flex flex-wrap items-center gap-2">
          {([["/app/talk", "Ask a doubt", MessageCircle], ["/app/revise", "Revise", RefreshCw], ["/app/exercises", "Exercises", PencilLine]] as const).map(([to, label, Icon]) => (
            <Link key={to} to={to} onClick={() => to !== "/app/talk" && voice.playClip?.("practice")} className="inline-flex min-h-10 items-center gap-1.5 rounded-full bg-white px-3.5 text-[14px] font-semibold text-primary">
              <Icon className="size-4" aria-hidden />
              {label}
            </Link>
          ))}
        </nav>
      </section>

      <SubjectsCard />
      </div>

      <div className="grid min-w-0 grid-cols-1 items-start gap-3 sm:grid-cols-2">
      <GlassCard title="Continue" icon={Play}>
        {cont ? (
          <button type="button" onClick={() => { voice.playClip?.("lesson"); nav(`/app/lesson?topic=${encodeURIComponent(cont.topic_id)}`); }} className="flex min-h-0 flex-1 flex-col items-start justify-center gap-1 rounded-2xl text-left">
            <span className="text-xs font-semibold uppercase tracking-[.4px] text-primary">{cont.reason === "revisit_due" ? "Revisit due" : cont.reason === "practice" ? "Practise" : "Next in your book"}</span>
            <span className={cn("line-clamp-2 text-[18px] font-semibold leading-snug", contTitle?.mainTamil && "ta")} lang={contTitle?.mainTamil ? "ta" : undefined}>{contTitle?.main}</span>
            {(contTitle?.sub || cont.page) && (
              <span className="flex w-full min-w-0 gap-1 text-xs text-ink-2">
                {contTitle?.sub && <span className={cn("min-w-0 truncate", contTitle.subTamil && "ta")} lang={contTitle.subTamil ? "ta" : undefined}>{contTitle.sub}</span>}
                {cont.page ? <span className="shrink-0">{contTitle?.sub ? "· " : ""}Page {cont.page}</span> : null}
              </span>
            )}
          </button>
        ) : (
          <Soon>{topics.state === "ok" && topics.data.topics.length === 0 ? "Your book is not loaded yet. Talk to Thunai meanwhile." : "Start any lesson and it shows up here."}</Soon>
        )}
      </GlassCard>

      <GlassCard title="Today" icon={CalendarCheck2} to="/app/todos" action="To-dos">
        <div className="flex min-h-0 items-center gap-3">
          <Ring value={listTotal ? listDone / listTotal : 0} label={`${listDone}/${listTotal}`} />
          <ul className="m-0 flex min-w-0 flex-1 list-none flex-col gap-1 p-0 text-[13px]">
            {todoItems
              ? todoItems.slice(0, 3).map((t) => {
                  const tt = todoTitle(t, me?.medium);
                  return <li key={t.id} className={cn("truncate", tt.tamil && "ta", t.done && "text-ink-2 line-through")} lang={tt.tamil ? "ta" : undefined}>{tt.text}</li>;
                })
              : revisits.slice(0, 3).map((t) => {
                  const tt = titleIn(t, me?.medium);
                  return <li key={t.revisit_id ?? t.topic_id} className={cn("truncate", tt.mainTamil && "ta")} lang={tt.mainTamil ? "ta" : undefined}>Revise: {tt.main}</li>;
                })}
            {listTotal === 0 && <li className="text-ink-2">Nothing due today.</li>}
          </ul>
        </div>
        {todos.state === "missing" && <p className="m-0 text-[11px] text-ink-2">Your own to-dos are coming soon. Revisions due are shown.</p>}
      </GlassCard>

      <GlassCard title="How I'm doing" icon={BarChart3} to="/app/progress" action="Progress" className="sm:col-span-2">
        {charts.state === "loading" && <div className="h-32 animate-pulse rounded-2xl bg-surface-mid" />}
        {charts.state === "missing" && <Soon>Charts are not available on this server yet.</Soon>}
        {charts.state === "error" && <Soon>{charts.message}</Soon>}
        {charts.state === "ok" && (
          <div className="grid min-w-0 grid-cols-1 gap-4 sm:grid-cols-[1.2fr_0.8fr_1.2fr] sm:gap-3">
            <WeekChart c={charts.data} lang={lang} />
            <IdeasChart subjects={charts.data.subjects} lang={lang} />
            <MasteryDonut m={charts.data.mastery} lang={lang} />
          </div>
        )}
      </GlassCard>

      <section data-card aria-label="More" className="grid min-w-0 grid-cols-2 gap-1.5 rounded-[24px] border border-white/70 bg-white/75 p-2 shadow-soft backdrop-blur-md sm:col-span-2 sm:grid-cols-4">
        {more.map(([to, label, Icon, line]) => (
          <Link key={to} to={to} className="flex min-h-14 min-w-0 items-center gap-2 rounded-2xl px-2 py-1.5 hover:bg-white">
            <Icon className="size-[18px] shrink-0 text-primary" aria-hidden />
            <span className="min-w-0">
              <b className="block truncate text-[14px]">{label}</b>
              <span className="block truncate text-[12px] text-ink-2">{line}</span>
            </span>
          </Link>
        ))}
      </section>
      </div>
    </div>
  );
}
