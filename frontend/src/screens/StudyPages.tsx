// To-dos, Study Coach and Notes (docs/api-pages.md). Until a route exists the page says "coming
// soon" and shows only what real data already gives (due revisits, this week's report, weak ideas).
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { CalendarCheck2, CalendarDays, Check, NotebookPen, Plus, Target, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { AnswerCardView } from "@/components/AnswerCard";
import { GlassCard, Ring, Soon } from "@/components/glass";
import { Button } from "@/components/ui/button";
import { cn } from "@/components/ui/utils";
import { describeError } from "@/lib/api";
import { parseCard } from "@/lib/card";
import { useLoad } from "@/lib/hooks";
import { pagesApi, todoTitle, type Todo } from "@/lib/pages";
import { useSession } from "@/state/session";
import { reportsApi } from "@/lib/progress";

const fmtDate = (d: string) => new Date(`${d}T00:00:00`).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short" });
const KIND: Record<string, string> = { homework: "Homework", revision: "Revision", exam: "Exam", own: "My item" };

function Head({ title, sub }: { title: string; sub: string }) {
  return (
    <div className="shrink-0">
      <h1 className="text-2xl font-bold">{title}</h1>
      <p className="m-0 mt-0.5 text-sm text-ink-2">{sub}</p>
    </div>
  );
}

function TodoRow({ t, onToggle, onDelete }: { t: Todo; onToggle?: () => void; onDelete?: () => void }) {
  const { me } = useSession();
  const tt = todoTitle(t, me?.medium);
  return (
    <li className="flex min-h-12 items-center gap-3 rounded-[16px] border border-outline-variant bg-white px-3 py-2">
      <button type="button" onClick={onToggle} disabled={!onToggle} aria-pressed={t.done} aria-label={t.done ? "Mark not done" : "Mark done"} className={cn("grid size-7 shrink-0 place-items-center rounded-full border-2", t.done ? "border-primary bg-primary text-white" : "border-outline")}>
        {t.done && <Check className="size-4" />}
      </button>
      <span className="min-w-0 flex-1">
        <span className={cn("block truncate text-[15px]", tt.tamil && "ta", t.done && "text-ink-2 line-through")} lang={tt.tamil ? "ta" : undefined}>{tt.text}</span>
        <span className="text-xs text-ink-2">{KIND[t.kind] ?? t.kind}{t.time ? ` · ${t.time}` : ""}{t.due ? ` · ${fmtDate(t.due)}` : ""}</span>
      </span>
      {onDelete && t.source !== "revisit" && (
        <button type="button" onClick={onDelete} className="grid size-10 shrink-0 place-items-center rounded-full text-ink-2 hover:bg-surface-mid" aria-label="Delete">
          <Trash2 className="size-4" />
        </button>
      )}
    </li>
  );
}

export function TodosPage() {
  const nav = useNavigate();
  const todos = useLoad(() => pagesApi.todos(7), []);
  const report = useLoad(() => reportsApi.me("week"), []);
  const [title, setTitle] = useState("");
  const [kind, setKind] = useState("homework");
  const [due, setDue] = useState("");

  const add = async (e: FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    try {
      // No date means today, so a ticked item stays on today's list instead of vanishing.
      await pagesApi.addTodo({ kind, title: title.trim(), due: due || todos.state === "ok" && todos.data.today || new Date().toISOString().slice(0, 10) });
      setTitle("");
      setDue("");
      todos.reload();
    } catch (err) {
      toast.error(describeError(err).en);
    }
  };
  const toggle = async (t: Todo) => {
    try {
      await pagesApi.updateTodo(t.id, { done: !t.done });
      todos.reload();
    } catch (err) {
      toast.error(describeError(err).en);
    }
  };
  const remove = async (t: Todo) => {
    try {
      await pagesApi.deleteTodo(t.id);
      todos.reload();
    } catch (err) {
      toast.error(describeError(err).en);
    }
  };

  const data = todos.state === "ok" ? todos.data : null;
  const today = data?.today ?? new Date().toISOString().slice(0, 10);
  const todayItems = data ? data.items.filter((t) => !t.due || t.due === today).sort((a, b) => (a.time ?? "99").localeCompare(b.time ?? "99")) : [];
  const later = data ? data.items.filter((t) => t.due && t.due > today) : [];
  const days = [...new Set(later.map((t) => t.due!))].sort();
  const revisits = report.state === "ok" ? report.data.due_revisits : [];

  return (
    <>
      <Head title="To-dos" sub="Homework, revision and exam dates in one list" />
      {todos.state === "missing" ? (
        <>
          <Soon>Your own list (homework, exam dates, reminders) is coming soon.</Soon>
          <GlassCard title="Revisions due now" icon={CalendarCheck2}>
            {revisits.length ? (
              <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
                {revisits.map((r) => (
                  <li key={r.revisit_id ?? r.topic_id}>
                    <button type="button" onClick={() => nav(`/app/lesson?topic=${encodeURIComponent(r.topic_id)}`)} className="flex min-h-12 w-full items-center gap-3 rounded-[16px] border border-outline-variant bg-white px-3 text-left">
                      <CalendarCheck2 className="size-5 shrink-0 text-primary" />
                      <span className="ta min-w-0 flex-1 truncate" lang="ta">{r.title_ta || r.title_en}</span>
                      {r.interval_days ? <span className="text-xs text-ink-2">{r.interval_days}-day revisit</span> : null}
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="m-0 text-sm text-ink-2">Nothing due. Finish a lesson and Thunai plans revisits on day 3, 7 and 21.</p>
            )}
          </GlassCard>
        </>
      ) : todos.state === "error" ? (
        <Soon>{todos.message}</Soon>
      ) : (
        <div className="grid min-w-0 grid-cols-1 gap-3 xl:grid-cols-2">
          <GlassCard title="Your list" icon={Plus}>
            <form onSubmit={add} className="flex flex-wrap gap-2">
              <input className="h-11 min-w-0 flex-1 basis-48 rounded-full border-[1.5px] border-outline bg-white px-4 outline-none focus:border-primary" placeholder="Add homework or a reminder" aria-label="New to-do" maxLength={120} value={title} onChange={(e) => setTitle(e.target.value)} />
              <select className="h-11 rounded-full border-[1.5px] border-outline bg-white px-3" aria-label="Kind" value={kind} onChange={(e) => setKind(e.target.value)}>
                <option value="homework">Homework</option>
                <option value="exam">Exam date</option>
                <option value="own">Reminder</option>
              </select>
              <input type="date" className="h-11 rounded-full border-[1.5px] border-outline bg-white px-3" aria-label="Due date" value={due} required={kind === "exam"} onChange={(e) => setDue(e.target.value)} />
              <Button type="submit" disabled={!title.trim()}><Plus />Add</Button>
            </form>
          </GlassCard>
          <GlassCard title="Today" icon={CalendarCheck2}>
            <div className="flex items-center gap-3">
              <Ring value={todayItems.length ? todayItems.filter((t) => t.done).length / todayItems.length : 0} label={`${todayItems.filter((t) => t.done).length}/${todayItems.length}`} />
              <p className="m-0 text-sm text-ink-2">{todayItems.length ? "Your day, in time order." : "Nothing for today."}</p>
            </div>
            <ul className="m-0 flex list-none flex-col gap-1.5 p-0">{todayItems.map((t) => <TodoRow key={t.id} t={t} onToggle={() => toggle(t)} onDelete={() => remove(t)} />)}</ul>
          </GlassCard>
          <GlassCard title="Next 7 days" icon={CalendarDays}>
            {days.length === 0 && <p className="m-0 text-sm text-ink-2">Nothing planned yet.</p>}
            {days.map((d) => (
              <section key={d}>
                <h3 className="mb-1 text-xs font-bold uppercase tracking-[.4px] text-ink-2">{fmtDate(d)}</h3>
                <ul className="m-0 flex list-none flex-col gap-1.5 p-0">{later.filter((t) => t.due === d).map((t) => <TodoRow key={t.id} t={t} onToggle={() => toggle(t)} onDelete={() => remove(t)} />)}</ul>
              </section>
            ))}
          </GlassCard>
          <GlassCard title="Check-ins" icon={Check}>
            {data && data.checkins.length ? (
              <ul className="m-0 flex list-none flex-col gap-1 p-0 text-sm">
                {data.checkins.map((c) => <li key={c.date}>{fmtDate(c.date)}: {c.minutes} min, {c.sessions} sessions, {c.ideas_covered} ideas</li>)}
              </ul>
            ) : (
              <p className="m-0 text-sm text-ink-2">Days you study show here.</p>
            )}
          </GlassCard>
        </div>
      )}
    </>
  );
}

export function CoachPage() {
  const nav = useNavigate();
  const coach = useLoad(() => pagesApi.coach(), []);
  const report = useLoad(() => reportsApi.me("week"), []);
  const r = report.state === "ok" ? report.data : null;
  const weakest = (r as unknown as { weakest?: { idea_id: string; topic_id: string; idea_ta?: string; idea_en?: string; topic_title_ta?: string; page?: number; label?: { en: string } }[] })?.weakest ?? [];
  return (
    <>
      <Head title="Study Coach" sub="Your next test and a plan for the week, from what you find hard" />
      <div className="grid min-w-0 grid-cols-1 gap-3 xl:grid-cols-3">
        <GlassCard title="Next test" icon={Target}>
          {coach.state === "ok" && coach.data.next_test ? (
            <>
              <p className="m-0 text-[17px] font-semibold">{coach.data.next_test.title}</p>
              <p className="m-0 text-sm text-ink-2">{fmtDate(coach.data.next_test.due)} · in {coach.data.next_test.days_left} days</p>
            </>
          ) : (
            <p className="m-0 text-sm text-ink-2">{coach.state === "missing" ? "Adding test dates is coming soon (in To-dos)." : "No test date yet. Add one in To-dos."}</p>
          )}
        </GlassCard>
        <GlassCard title="This week" icon={CalendarDays}>
          <div className="grid grid-cols-3 gap-2 text-center">
            {[[Math.round(r?.minutes ?? 0), "minutes"], [r?.sessions ?? 0, "sessions"], [r?.ideas.covered ?? 0, "ideas"]].map(([v, l]) => (
              <div key={String(l)} className="rounded-2xl bg-surface-low py-2"><b className="block text-[20px] tabular-nums">{v}</b><span className="text-xs text-ink-2">{l}</span></div>
            ))}
          </div>
        </GlassCard>
        <GlassCard title="Practise these" icon={NotebookPen}>
          {weakest.length ? (
            <ul className="m-0 flex list-none flex-col gap-1.5 p-0">
              {weakest.slice(0, 4).map((w) => (
                <li key={w.idea_id}>
                  <button type="button" onClick={() => nav(`/app/lesson?topic=${encodeURIComponent(w.topic_id)}`)} className="w-full rounded-[14px] border border-outline-variant bg-white px-3 py-2 text-left">
                    <span className="ta block truncate text-[15px]" lang="ta">{w.idea_ta || w.idea_en}</span>
                    <span className="text-xs text-ink-2">{w.label?.en}{w.page ? ` · page ${w.page}` : ""}</span>
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="m-0 text-sm text-ink-2">After you teach a topic back, the ideas that need more practice show here.</p>
          )}
        </GlassCard>
      </div>
      <GlassCard title="Week planner" icon={CalendarDays}>
        {coach.state === "ok" ? (
          coach.data.week.every((d) => d.items.length === 0) ? (
            <p className="m-0 text-sm text-ink-2">{coach.data.note || "Nothing to plan yet. Study a lesson first."}</p>
          ) : (
            <ul className="m-0 grid list-none grid-cols-1 gap-2 p-0 sm:grid-cols-2 xl:grid-cols-7">
              {coach.data.week.map((d) => (
                <li key={d.date} className="min-w-0 rounded-[16px] bg-surface-low p-2">
                  <p className="m-0 text-xs font-bold text-ink-2">{fmtDate(d.date)}</p>
                  {d.items.map((it, i) => (
                    <button key={i} type="button" onClick={() => nav(`/app/lesson?topic=${encodeURIComponent(it.topic_id)}`)} className="mt-1 block w-full rounded-xl bg-white px-2 py-1.5 text-left text-[13px]">
                      <span className="ta block truncate" lang="ta">{it.title_ta || it.title_en}</span>
                      {it.minutes ? <span className="text-[11px] text-ink-2">{it.minutes} min</span> : null}
                    </button>
                  ))}
                </li>
              ))}
            </ul>
          )
        ) : (
          <p className="m-0 text-sm text-ink-2">{coach.state === "missing" ? "The week planner is coming soon. It will be built from your weak ideas and revisits." : coach.state === "error" ? coach.message : "Loading…"}</p>
        )}
      </GlassCard>
    </>
  );
}

export function NotesPage() {
  const [q, setQ] = useState("");
  const notes = useLoad(() => pagesApi.notes(q.trim()), [q]);
  return (
    <>
      <Head title="Notes" sub="Answers you saved from Talk" />
      {notes.state === "missing" ? (
        <Soon>Notes are coming soon. You will save any answer card with one tap.</Soon>
      ) : (
        <>
          <input className="ta h-11 rounded-full border-[1.5px] border-outline bg-white px-4 outline-none focus:border-primary" lang="ta" placeholder="Search notes" aria-label="Search notes" value={q} onChange={(e) => setQ(e.target.value)} />
          {notes.state === "ok" && notes.data.notes.length === 0 && <p className="m-0 text-ink-2">No notes yet.</p>}
          <ul className="m-0 grid list-none grid-cols-1 gap-3 p-0 xl:grid-cols-2">
            {notes.state === "ok" &&
              notes.data.notes.map((n) => {
                const card = n.card ? parseCard(n.card) : null;
                return (
                  <li key={n.id} className="flex min-w-0 flex-col gap-2">
                    {card?.ok ? <AnswerCardView card={card.card} /> : <div className="rounded-[20px] border border-outline-variant bg-white p-3"><b>{n.title}</b>{n.text && <p className="ta m-0" lang="ta">{n.text}</p>}</div>}
                    <Button
                      variant="ghost"
                      className="self-start"
                      onClick={async () => {
                        try {
                          await pagesApi.deleteNote(n.id);
                          notes.reload();
                        } catch (e) {
                          toast.error(describeError(e).en);
                        }
                      }}
                    >
                      <Trash2 />
                      Delete
                    </Button>
                  </li>
                );
              })}
          </ul>
        </>
      )}
    </>
  );
}
