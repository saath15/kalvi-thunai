// Books: the class book as a map (chapters, topics, what was explained); a topic opens the talk,
// search, never more than 12 topic cards at once. Tapping a topic starts the lesson straight away:
// Thunai confirms out loud.
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { BookOpen, ChevronDown, MessageCircle, RefreshCw, Search, Sprout } from "lucide-react";
import { EmptyState, G } from "@/components/bits";
import { SUBJECTS, UnitTile } from "@/components/visuals";
import { Button } from "@/components/ui/button";
import { cn } from "@/components/ui/utils";
import { api, describeError } from "@/lib/api";
import { bookApi, chapterCards, MAX_TOPIC_CARDS, reportsApi, withAllUnits, type Progress, type TopicStatus } from "@/lib/progress";
import { useLoad } from "@/lib/hooks";
import { titleIn } from "@/lib/text";
import { loadTopics, type TopicLoad } from "@/lib/topics";
import { hidesTamil, useT } from "@/i18n";
import { useSession } from "@/state/session";
import { useTalkAbout } from "@/lib/talkAbout";

const STATUS: Record<TopicStatus, { label: string; cls: string }> = {
  new: { label: "New", cls: "bg-surface-mid text-ink-2" },
  in_progress: { label: "In progress", cls: "bg-amber-container text-on-amber-container" },
  done: { label: "Done", cls: "bg-primary-container text-on-primary-container" },
};
type Filter = "all" | TopicStatus;
const CHAPTERS_SHOWN = 6;

export default function Lessons() {
  const { me } = useSession();
  const { d } = useT();
  const [data, setData] = useState<TopicLoad | null>(null);
  const [progress, setProgress] = useState<Progress | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");
  const [params] = useSearchParams();
  const [open, setOpen] = useState<string | null>(params.get("chapter"));
  const [showAll, setShowAll] = useState(false);
  const [subject, setSubject] = useState(params.get("subject") || "science");

  const load = async () => {
    setError(null);
    try {
      setData(await loadTopics(api.topics, me?.class, me?.medium));
    } catch (err) {
      setError(describeError(err).en);
      setData({ topics: [], otherMedium: false });
    }
    reportsApi.progress().then(setProgress).catch(() => setProgress(null));
  };
  useEffect(() => {
    void load();
  }, [me?.class, me?.medium]); // eslint-disable-line react-hooks/exhaustive-deps

  const units = useLoad(() => bookApi.units(me?.class, me?.medium), [me?.class, me?.medium]);
  const chapters = useMemo(() => withAllUnits(chapterCards(data?.topics ?? [], progress), units.state === "ok" ? units.data.units : null), [data, progress, units]);
  const q = query.trim().toLowerCase();
  const shownChapters = chapters.filter((c) => filter === "all" || c.status === filter || c.topics.some((t) => t.status === filter));
  const searchHits = q ? chapters.flatMap((c) => c.topics).filter((t) => t.title_en.toLowerCase().includes(q) || t.title_ta.includes(query.trim())).slice(0, MAX_TOPIC_CARDS) : [];
  const talkAbout = useTalkAbout();
  // The lesson's opening line plays at the tap, before the lesson socket round trip.
  const start = (topicId: string) => talkAbout({ topic_id: topicId });
  // The title in the profile's medium; the other language is a small subtitle when it fits.
  const topicButton = (t: (typeof chapters)[number]["topics"][number]) => {
    const tt = titleIn(t, me?.medium, hidesTamil(d));
    return (
    <li key={t.id} className="min-w-0">
      <button type="button" onClick={() => start(t.id)} className="flex w-full items-center gap-3 rounded-[18px] border border-outline-variant bg-white px-3 py-2.5 text-left hover:shadow-soft">
        <BookOpen className="size-5 shrink-0 text-primary" aria-hidden />
        <span className="min-w-0 flex-1">
          <span className={cn("block truncate text-[17px] font-semibold", tt.mainTamil && "ta")} lang={tt.mainTamil ? "ta" : undefined}>{tt.main}</span>
          <span className="flex min-w-0 gap-1 text-[13px] text-ink-2">
            {tt.sub && <span className={cn("min-w-0 truncate", tt.subTamil && "ta")} lang={tt.subTamil ? "ta" : undefined} data-bilingual-term={tt.subTamil ? "" : undefined}>{tt.sub}</span>}
            <span className="shrink-0">{tt.sub ? "· " : ""}page {t.page}</span>
          </span>
        </span>
        <span className={cn("shrink-0 rounded-full px-2 py-0.5 text-[11px] font-semibold", STATUS[t.status].cls)}>{STATUS[t.status].label}</span>
      </button>
    </li>
    );
  };

  return (
    <>
      <div className="hscroll no-scrollbar -mx-1 gap-2 px-1" role="tablist" aria-label="Subjects">
        {SUBJECTS.map((sub) => (
          <button key={sub.id} type="button" role="tab" aria-selected={subject === sub.id} onClick={() => setSubject(sub.id)} className={cn("inline-flex min-h-11 items-center gap-2 rounded-full border px-4 text-[14px] font-semibold", subject === sub.id ? "border-transparent bg-primary text-white" : "border-outline-variant bg-white text-ink")}>
            <sub.icon className="size-4" aria-hidden />
            {d === "ta" ? sub.ta : sub.en}
          </button>
        ))}
      </div>
      {subject !== "science" ? (
        <OtherSubject subject={subject} />
      ) : (
      <>
      <div className="flex shrink-0 flex-wrap items-center gap-2">
        <h2 className="mr-auto text-[17px] font-bold">{me ? `Class ${me.class} books` : "Books"}</h2>
        <div className="flex gap-1 rounded-full bg-surface-mid p-1" role="radiogroup" aria-label="Filter topics">
          {(["all", "new", "in_progress", "done"] as Filter[]).map((f) => (
            <button key={f} type="button" role="radio" aria-checked={filter === f} onClick={() => setFilter(f)} className={cn("min-h-9 rounded-full px-3 text-[13px] font-semibold", filter === f ? "bg-white text-primary shadow-sm" : "text-ink-2")}>
              {f === "all" ? "All" : STATUS[f].label}
            </button>
          ))}
        </div>
      </div>

      {data?.otherMedium && <p className="m-0 shrink-0 rounded-2xl bg-tertiary-container px-4 py-2 text-sm text-on-tertiary-container">These topics come from the Class {me?.class} English-medium book.</p>}

      {(data?.topics.length ?? 0) > 0 && (
        <label className="flex h-11 shrink-0 items-center gap-2 rounded-full border-[1.5px] border-outline bg-white px-4 focus-within:border-primary">
          <Search className="size-5 shrink-0 text-ink-2" aria-hidden />
          <input className="min-w-0 flex-1 bg-transparent outline-none" placeholder="Find a topic" value={query} onChange={(e) => setQuery(e.target.value)} aria-label="Find a topic" />
        </label>
      )}

      {data === null && <div className="h-24 shrink-0 animate-pulse rounded-[24px] bg-surface-mid" aria-label="Loading topics" />}
      {error && <EmptyState icon={RefreshCw} gradient={G.amber} title="Your books could not be opened" action={<Button variant="outline" onClick={load}><RefreshCw />Try again</Button>}>{error}</EmptyState>}
      {data && !error && data.topics.length === 0 && (
        <EmptyState icon={Sprout} title={me ? `Your Class ${me.class} book` : "Your book"} action={<Button asChild><Link to="/app/doubt"><MessageCircle />Ask Thunai a doubt</Link></Button>}>
          Ask Thunai about any topic in your book, by typing or by voice. Lesson cards show here once the server has this class's lesson packs.
        </EmptyState>
      )}

      {q ? (
        searchHits.length ? <ul className="m-0 grid list-none grid-cols-1 gap-2 p-0 2xl:grid-cols-2">{searchHits.map(topicButton)}</ul> : <p className="m-0 text-ink-2">No topic matches “{query}”.</p>
      ) : (
        <>
        <ul className="m-0 grid list-none grid-cols-1 gap-2 p-0 md:grid-cols-2">
          {(showAll || filter !== "all" ? shownChapters : shownChapters.slice(0, CHAPTERS_SHOWN)).map((c) => {
            const isOpen = open === c.key;
            const topics = c.topics.filter((t) => filter === "all" || t.status === filter).slice(0, MAX_TOPIC_CARDS);
            return (
              <li key={c.key} className={cn("min-w-0 rounded-[20px] border border-outline-variant bg-white", isOpen && "md:col-span-2")}>
                <button type="button" onClick={() => setOpen(isOpen ? null : c.key)} aria-expanded={isOpen} className="flex min-h-12 w-full items-center gap-2.5 px-3.5 py-2 text-left">
                  <UnitTile title={c.title} index={Number(c.key) || 0} size={40} />
                  <span className="min-w-0 flex-1">
                    <b className="block truncate text-[16px]">{c.title}</b>
                    <span className="mt-1 flex items-center gap-2">
                      <span className="h-1.5 w-16 shrink-0 overflow-hidden rounded-full bg-surface-high" aria-hidden>
                        <span className="block h-full rounded-full bg-primary" style={{ width: `${Math.round((c.done / c.topics.length) * 100)}%` }} />
                      </span>
                      <span className="text-xs text-ink-2">{c.noPack ? "Talk about this unit" : `${c.done} of ${c.topics.length} explained`}</span>
                    </span>
                  </span>
                  <span className={cn("shrink-0 rounded-full px-2.5 py-1 text-xs font-semibold", STATUS[c.status].cls)}>{STATUS[c.status].label}</span>
                  <ChevronDown className={cn("size-5 shrink-0 transition-transform", isOpen && "rotate-180")} aria-hidden />
                </button>
                {isOpen && c.noPack && (
                  <div className="px-3 pb-3">
                    <Button variant="tonal" onClick={() => talkAbout({ subject: "science", unit_no: Number(c.key) })}><MessageCircle />Talk about {c.title}</Button>
                  </div>
                )}
                {isOpen && !c.noPack && <ul className="m-0 grid list-none grid-cols-1 gap-2 px-3 pb-3 md:grid-cols-2">{topics.map(topicButton)}</ul>}
              </li>
            );
          })}
        </ul>
        {filter === "all" && shownChapters.length > CHAPTERS_SHOWN && (
          <Button variant="ghost" className="self-start" onClick={() => setShowAll((x) => !x)}>
            <ChevronDown className={cn(showAll && "rotate-180")} />
            {showAll ? "Show fewer chapters" : `Show all ${shownChapters.length} chapters`}
          </Button>
        )}
        </>
      )}

      </>
      )}
    </>
  );
}

/** Maths, Social Science, English, Tamil: the book's units from GET /api/book/units for this
 *  class and medium; each unit asks Thunai about it. Without units, one real action (ask Thunai). */
function OtherSubject({ subject }: { subject: string }) {
  const talk = useTalkAbout();
  const { me } = useSession();
  const { d } = useT();
  const meta = SUBJECTS.find((x) => x.id === subject);
  const name = (d === "ta" ? meta?.ta : meta?.en) ?? subject;
  const units = useLoad(() => bookApi.units(me?.class, me?.medium, subject), [me?.class, me?.medium, subject]);
  const list = units.state === "ok" ? units.data.units.slice().sort((a, b) => a.unit_no - b.unit_no) : [];
  if (units.state === "loading") return <div className="h-24 shrink-0 animate-pulse rounded-[24px] bg-surface-mid" />;
  if (!list.length)
    return (
      <EmptyState icon={Sprout} title={`${name}, Class ${me?.class ?? ""}`} action={<Button asChild><Link to={`/app/doubt?subject=${subject}`}><MessageCircle />Ask Thunai about {name}</Link></Button>}>
        Ask Thunai anything about {name}, by typing or by voice.
      </EmptyState>
    );
  return (
    <>
      <h2 className="text-[17px] font-bold">{name} · Class {me?.class}</h2>
      <ul className="m-0 grid list-none grid-cols-1 gap-2 p-0 md:grid-cols-2">
        {list.map((u) => (
          <li key={u.unit_no} className="min-w-0">
            <button type="button" onClick={() => talk({ subject, unit_no: u.unit_no })} className="w-full text-left flex min-h-12 items-center gap-2.5 rounded-[20px] border border-outline-variant bg-white px-3.5 py-2 hover:shadow-soft">
              <UnitTile title={u.title} index={u.unit_no} size={40} />
              <span className="min-w-0 flex-1">
                <b className="block truncate text-[16px]">{u.unit_no}. {u.title}</b>
                <span className="text-xs text-ink-2">{u.page ? `Page ${u.page} · ` : ""}Talk about this unit</span>
              </span>
              <MessageCircle className="size-5 shrink-0 text-primary" aria-hidden />
            </button>
          </li>
        ))}
      </ul>
    </>
  );
}