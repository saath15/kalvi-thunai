// Home overview: light glass cards in two columns. Fits one 1366x768 laptop screen without page
// scroll; stacks on phones. Left: greeting and the subjects grid. Right: Continue, Today, three
// simple charts (docs/api-home.md) and one-line links to Coach, History, Notes and Reports.
// Real data only. Continue and the subject cards share GET /api/progress/subjects.
import { Link } from "react-router-dom";
import { BarChart3, CalendarCheck2, GraduationCap, History as HistoryIcon, MessageCircle, NotebookPen, PencilLine, Play, RefreshCw, Target } from "lucide-react";
import { IdeasChart, MasteryDonut, WeekChart } from "@/components/charts";
import { Blobs, GlassCard, Ring, Soon } from "@/components/glass";
import { cn } from "@/components/ui/utils";
import { chartsApi, langOf, subjectName } from "@/lib/charts";
import { useLoad } from "@/lib/hooks";
import { KIND_LABEL, pagesApi, dayLabel, todoTitle } from "@/lib/pages";
import { SubjectsCard } from "@/components/SubjectsCard";
import { reportsApi } from "@/lib/progress";
import { ideasN, levelOf, plural, titleIn } from "@/lib/text";

import { firstStart, latestRecent, subjectsApi, type SubjectUnit } from "@/lib/subjects";
import { hidesTamil, useT } from "@/i18n";
import { useSession } from "@/state/session";
import { useVoiceState } from "@/state/voice";
import { friendlyError } from "@/lib/errors";
import { aboutUnit, useTalkAbout } from "@/lib/talkAbout";

export default function Overview() {
  const { me } = useSession();
  const voice = useVoiceState();
  const talkAbout = useTalkAbout();
  const report = useLoad(() => reportsApi.me("week"), [me?.id]);
  const history = useLoad(() => pagesApi.history(3), [me?.id]);
  const todos = useLoad(() => pagesApi.todos(1), [me?.id]);
  const coach = useLoad(() => pagesApi.coach(), [me?.id]);
  const notes = useLoad(() => pagesApi.notes("", 3), [me?.id]);
  const charts = useLoad(() => chartsApi.get(), [me?.id]);
  const i18n = useT();
  const tx = i18n.t;
  const lang = langOf(me?.talk_language);

  const r = report.state === "ok" ? report.data : null;
  // One source for "ideas explained": the charts route (ideas strong in mastery), so the hero and
  // the "Ideas I can explain" chart always agree.
  const explained = charts.state === "ok" ? charts.data.subjects.reduce((s, x) => s + (x.explained || 0), 0) : 0;
  const { level } = levelOf(explained);
  const first = me?.display_name?.split(" ")[0];
  const today = new Date().toLocaleDateString("en-IN", { weekday: "long", day: "numeric", month: "long" });
  // Continue and the subject cards read the same source: the newest recent unit across subjects.
  const subs = useLoad(() => subjectsApi.list(), [me?.id]);
  const cont = subs.state === "ok" ? latestRecent(subs.data.subjects) : null;
  const start = subs.state === "ok" && !cont ? firstStart(subs.data.subjects) : null;
  // Same as tapping a unit on a subject card: the talk opens on it.
  const openUnit = (subject: string, u: SubjectUnit) => {
    talkAbout(aboutUnit(subject, u));
  };

  // Today's list: the to-dos API when it exists, else the real due revisits.
  const todoItems = todos.state === "ok" ? todos.data.items.filter((t) => !t.due || t.due <= todos.data.today) : null;
  const revisits = r?.due_revisits ?? [];
  const listTotal = todoItems ? todoItems.length : revisits.length;
  const listDone = todoItems ? todoItems.filter((t) => t.done).length : 0;

  // One line each for the smaller pages, from their real data.
  const lastSession = history.state === "ok" ? history.data.sessions[0] : undefined;
  const more: [string, string, typeof Target, string][] = [
    ["/app/coach", tx("nav.coach"), Target, coach.state === "ok" && coach.data.next_test ? `${coach.data.next_test.title} in ${plural(coach.data.next_test.days_left, "day")}` : "Add a test to plan for"],
    ["/app/history", tx("nav.history"), HistoryIcon, lastSession ? `${lastSession.title || lastSession.summary || KIND_LABEL[lastSession.kind]?.en || lastSession.kind} · ${dayLabel(lastSession.started_at)}` : "Sessions show here"],
    ["/app/notes", tx("nav.notes"), NotebookPen, notes.state === "ok" && notes.data.notes.length ? notes.data.notes[0].title : "Save an answer card"],
    ["/app/reports", tx("nav.reports"), GraduationCap, r && r.sessions > 0 ? `${plural(r.sessions, "session")} this week` : "After your first talk"],
  ];

  return (
    <div className="relative grid min-w-0 grid-cols-1 items-start gap-3 lg:grid-cols-2">
      <Blobs />
      <div className="flex min-w-0 flex-col gap-3">

      <section data-card className="flex min-w-0 flex-col gap-1.5 rounded-[24px] bg-gradient-to-br from-primary to-[#3f8a43] p-4 text-white shadow-soft lg:py-3">
        <p className="m-0 text-[13px] text-[#dff5dc]">{today}{me ? ` · Class ${me.class}` : ""}</p>
        <h1 className="text-[24px] font-bold leading-tight">{tx("home.hello", { name: first ? ` ${first}` : "" })} <span className={cn("text-[15px] font-medium text-[#e9fbe6]", i18n.taClass)} lang={i18n.lang}>{tx("home.ask")}</span></h1>
        <div className="mt-1 flex flex-wrap items-center gap-2 text-[13px] font-semibold">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-white/20 py-0.5 pl-0.5 pr-2.5"><Ring value={(explained % 10) / 10} size={26} stroke={3} label={<span className="text-[10px] text-white">{level}</span>} />{tx("home.level", { level, n: explained, ideas: ideasN(explained) })}</span>
        </div>

        <nav aria-label="Quick actions" className="mt-1 flex flex-wrap items-center gap-2">
          {([["/app/doubt", tx("home.askDoubt"), MessageCircle], ["/app/revise", tx("nav.revise"), RefreshCw], ["/app/exercises", tx("nav.exercises"), PencilLine]] as const).map(([to, label, Icon]) => (
            <Link key={to} to={to} onClick={() => to !== "/app/doubt" && voice.playClip?.("practice")} className="inline-flex min-h-10 items-center gap-1.5 rounded-full bg-white px-3.5 text-[14px] font-semibold text-primary">
              <Icon className="size-4" aria-hidden />
              {label}
            </Link>
          ))}
        </nav>
      </section>

      <SubjectsCard subs={subs} />
      </div>

      <div className="grid min-w-0 grid-cols-1 items-start gap-3 sm:grid-cols-2">
      <GlassCard title={tx("home.continue")} icon={Play} className="lg:max-xl:p-3">
        {cont ? (
          <button type="button" onClick={() => openUnit(cont.subject, cont.unit)} className="flex min-h-0 flex-1 flex-col items-start justify-center gap-1 rounded-2xl text-left" data-continue={`${cont.subject}:${cont.unit.unit_no}`}>
            <span className="text-xs font-semibold uppercase tracking-[.4px] text-primary">{subjectName(cont.subject, i18n.d === "ta" ? "tamil" : "english")}{cont.unit.page ? ` · page ${cont.unit.page}` : ""}</span>
            <span className="line-clamp-2 text-[18px] font-semibold leading-snug" data-bilingual-term={/[\u0B80-\u0BFF]/.test(cont.unit.title) ? "" : undefined}>{cont.unit.unit_no}. {cont.unit.title}</span>
          </button>
        ) : subs.state === "loading" ? (
          <div className="h-14 animate-pulse rounded-2xl bg-surface-mid" />
        ) : start ? (
          <button type="button" onClick={() => openUnit(start.subject, start.unit)} className="flex min-h-0 flex-1 flex-col items-start justify-center gap-1 rounded-2xl text-left" data-continue="start">
            <span className="text-xs font-semibold uppercase tracking-[.4px] text-primary">{tx("home.startHere")} · {subjectName(start.subject, i18n.d === "ta" ? "tamil" : "english")}</span>
            <span className="line-clamp-2 text-[18px] font-semibold leading-snug" data-bilingual-term={/[\u0B80-\u0BFF]/.test(start.unit.title) ? "" : undefined}>{start.unit.unit_no}. {start.unit.title}</span>
            <span className="text-xs text-ink-2">{tx("home.startAny")}</span>
          </button>
        ) : (
          <Soon>{tx("home.startAny")}</Soon>
        )}
      </GlassCard>
      <GlassCard title={tx("home.today")} icon={CalendarCheck2} to="/app/todos" action={tx("nav.todos")} className="lg:max-xl:p-3">
        <div className="flex min-h-0 items-center gap-3">
          <Ring value={listTotal ? listDone / listTotal : 0} label={`${listDone}/${listTotal}`} />
          <ul className="m-0 flex min-w-0 flex-1 list-none flex-col gap-1 p-0 text-[13px]">
            {todoItems
              ? todoItems.slice(0, 3).map((t) => {
                  const tt = todoTitle(t, me?.medium, hidesTamil(i18n.d));
                  return <li key={t.id} className={cn("truncate", tt.tamil && "ta", t.done && "text-ink-2 line-through")} lang={tt.tamil ? "ta" : undefined}>{tt.text}</li>;
                })
              : revisits.slice(0, 3).map((t) => {
                  const tt = titleIn(t, me?.medium, hidesTamil(i18n.d));
                  return <li key={t.revisit_id ?? t.topic_id} className={cn("truncate", tt.mainTamil && "ta")} lang={tt.mainTamil ? "ta" : undefined}>{tx("home.reviseItem", { title: tt.main })}</li>;
                })}
            {listTotal === 0 && <li className="text-ink-2">{tx("home.nothingDue")}</li>}
          </ul>
        </div>
      </GlassCard>

      <GlassCard title={tx("home.howDoing")} icon={BarChart3} to="/app/progress" action={tx("home.progress")} className="sm:col-span-2 lg:max-xl:p-3">
        {charts.state === "loading" && <div className="h-32 animate-pulse rounded-2xl bg-surface-mid" />}
        {charts.state === "missing" && <Soon>{friendlyError("generic")}</Soon>}
        {charts.state === "error" && <Soon>{charts.message}</Soon>}
        {charts.state === "ok" && (
          <div className="grid min-w-0 grid-cols-1 gap-4 sm:grid-cols-[1.1fr_0.9fr_1fr] sm:gap-3 xl:grid-cols-[1.2fr_0.8fr_1.2fr]">
            <WeekChart c={charts.data} lang={lang} />
            <IdeasChart subjects={charts.data.subjects} lang={lang} />
            <MasteryDonut m={charts.data.mastery} lang={lang} />
          </div>
        )}
      </GlassCard>

      <section data-card aria-label="More" className="grid min-w-0 grid-cols-2 gap-1.5 rounded-[24px] border border-white/70 bg-white/75 p-2 shadow-soft backdrop-blur-md sm:col-span-2 sm:grid-cols-4">
        {more.map(([to, label, Icon, line]) => (
          <Link key={to} to={to} className="flex min-h-11 min-w-0 items-center gap-2 rounded-2xl px-2 py-1 hover:bg-white xl:min-h-14 xl:py-1.5" title={line}>
            <Icon className="size-[18px] shrink-0 text-primary" aria-hidden />
            <span className="min-w-0">
              <b className="block truncate text-[14px]">{label}</b>
              {/* The one-line status shows from 1280 up; 1024 laptops keep the links short so Home fits. */}
              <span className="hidden truncate text-[12px] text-ink-2 xl:block">{line}</span>
            </span>
          </Link>
        ))}
      </section>
      </div>
    </div>
  );
}
