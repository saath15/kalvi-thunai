// Talk and History as chats (docs/api-sessions.md). Left: session list with "+ New session",
// groups Today / Yesterday / This week / Older, search, rename, pin, delete (a drawer on phones).
// Top: open sessions as tabs (max 5, closable, a red dot on the live one). A session shows its
// header (title, chips, duration, turns, summary, follow-ups) and two tabs: Chat (the thread with
// its cards) and Voice (the spoken timeline; Thunai's replies play through the one audio player).
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { useNavigate, useParams } from "react-router-dom";
import * as Dialog from "@radix-ui/react-dialog";
import { Check, History as HistoryIcon, MessageCircle, NotebookPen, Pencil, Pin, PinOff, Play, Plus, RotateCcw, Search, Trash2, Volume2, X } from "lucide-react";
import { toast } from "sonner";
import { AnswerCardView } from "@/components/AnswerCard";
import { BottomSheet } from "@/components/BottomSheet";
import { Soon } from "@/components/glass";
import { ThunaiFace } from "@/components/visuals";
import { Button } from "@/components/ui/button";
import { cn } from "@/components/ui/utils";
import { ChatPanel } from "@/chat/ChatPanel";
import { useSuggestions } from "@/app/Shell";
import { useChat } from "@/chat/ChatProvider";
import { describeError } from "@/lib/api";
import { parseCard } from "@/lib/card";
import { store, useIsTablet, useLoad } from "@/lib/hooks";
import { pagesApi } from "@/lib/pages";
import { closeTab, duration, groupSessions, openTab, sessionsApi, type SessionItem, type SessionTurn } from "@/lib/sessions";
import { useVoiceState } from "@/state/voice";

const TABS_KEY = "kt.sessionTabs";
const readTabs = (): string[] => {
  try {
    const t = JSON.parse(store.get(TABS_KEY) || "[]");
    return Array.isArray(t) ? t.filter((x) => typeof x === "string").slice(0, 5) : [];
  } catch {
    return [];
  }
};
const clock = (s: number) => new Date(s * 1000).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });

function SessionList({ list, activeId, onPick, onNew, reload, query, setQuery }: {
  list: { pinned: SessionItem[]; sessions: SessionItem[] } | null;
  activeId: string;
  onPick: (id: string) => void;
  onNew: () => void;
  reload: () => void;
  query: string;
  setQuery: (q: string) => void;
}) {
  const [renaming, setRenaming] = useState<number | null>(null);
  const [name, setName] = useState("");
  const [confirm, setConfirm] = useState<SessionItem | null>(null);
  const act = async (fn: () => Promise<unknown>, ok?: string) => {
    try {
      await fn();
      if (ok) toast.success(ok);
      reload();
    } catch (e) {
      toast.error(describeError(e).en);
    }
  };
  const rename = (e: FormEvent, s: SessionItem) => {
    e.preventDefault();
    const t = name.trim().slice(0, 60);
    setRenaming(null);
    if (t && t !== s.title) void act(() => sessionsApi.patch(s.id, { title: t }));
  };
  const row = (s: SessionItem) => {
    const on = String(s.id) === activeId;
    return (
      <li key={s.id} className={cn("rounded-[16px] border", on ? "border-primary bg-primary-container" : "border-transparent bg-white")}>
        {renaming === s.id ? (
          <form onSubmit={(e) => rename(e, s)} className="flex items-center gap-1 p-1.5">
            <input autoFocus maxLength={60} value={name} onChange={(e) => setName(e.target.value)} aria-label="New title" className="h-10 min-w-0 flex-1 rounded-full border border-outline bg-white px-3 outline-none focus:border-primary" />
            <button type="submit" className="grid size-10 place-items-center rounded-full hover:bg-surface-mid" aria-label="Save title"><Check className="size-4" /></button>
          </form>
        ) : (
          <div className="flex items-center">
            <button type="button" onClick={() => onPick(String(s.id))} className="min-w-0 flex-1 px-3 py-2 text-left" aria-current={on ? "page" : undefined}>
              <span className="flex items-center gap-1.5">
                {s.live && <span className="size-2 shrink-0 rounded-full bg-error" aria-label="live" />}
                {s.pinned && <Pin className="size-3.5 shrink-0 text-primary" aria-label="pinned" />}
                <span className="truncate text-[14px] font-semibold">{s.title || "Session"}</span>
              </span>
              <span className="mt-0.5 flex items-center gap-1.5 text-[11px] text-ink-2">
                <span className="rounded-full bg-surface-mid px-1.5 py-px capitalize">{s.subject || s.kind}</span>
                {clock(s.last_activity || s.started_at)}
                {s.turns ? ` · ${s.turns} turns` : ""}
              </span>
            </button>
            {on && (
              <span className="flex shrink-0 pr-1">
                <button type="button" className="grid size-10 place-items-center rounded-full hover:bg-white" aria-label="Rename" onClick={() => { setRenaming(s.id); setName(s.title); }}><Pencil className="size-4" /></button>
                <button type="button" className="grid size-10 place-items-center rounded-full hover:bg-white" aria-label={s.pinned ? "Unpin" : "Pin"} onClick={() => act(() => sessionsApi.patch(s.id, { pinned: !s.pinned }))}>{s.pinned ? <PinOff className="size-4" /> : <Pin className="size-4" />}</button>
                <button type="button" className="grid size-10 place-items-center rounded-full hover:bg-white" aria-label="Delete" onClick={() => setConfirm(s)}><Trash2 className="size-4" /></button>
              </span>
            )}
          </div>
        )}
      </li>
    );
  };
  const items = list?.sessions ?? [];
  return (
    <div className="flex min-h-0 min-w-0 flex-col gap-2">
      <Button onClick={onNew} className="w-full"><Plus />New session</Button>
      <label className="flex h-11 items-center gap-2 rounded-full border-[1.5px] border-outline bg-white px-3 focus-within:border-primary">
        <Search className="size-4 shrink-0 text-ink-2" aria-hidden />
        <input className="ta min-w-0 flex-1 bg-transparent outline-none" lang="ta" placeholder="Search sessions" aria-label="Search sessions" value={query} onChange={(e) => setQuery(e.target.value)} />
      </label>
      <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain pr-1">
        {list === null && <div className="h-24 animate-pulse rounded-[16px] bg-surface-mid" />}
        {list && list.pinned.length + items.length === 0 && <p className="m-0 px-1 text-sm text-ink-2">{query ? "Nothing found." : "No sessions yet. Talk to Thunai and they show up here."}</p>}
        {list && list.pinned.length > 0 && (
          <section className="mb-2">
            <h3 className="mb-1 px-1 text-[11px] font-bold uppercase tracking-[.4px] text-ink-2">Pinned</h3>
            <ul className="m-0 flex list-none flex-col gap-1 p-0">{list.pinned.map(row)}</ul>
          </section>
        )}
        {groupSessions(items).map((g) => (
          <section key={g.group} className="mb-2">
            <h3 className="mb-1 px-1 text-[11px] font-bold uppercase tracking-[.4px] text-ink-2">{g.group}</h3>
            <ul className="m-0 flex list-none flex-col gap-1 p-0">{g.items.map(row)}</ul>
          </section>
        ))}
      </div>
      <BottomSheet open={!!confirm} onOpenChange={(o) => !o && setConfirm(null)} title="Delete this session?" description="Its words, cards and Thunai's recorded replies are deleted. This cannot be undone.">
        <div className="flex flex-wrap gap-2">
          <Button variant="destructive" onClick={() => { const s = confirm; setConfirm(null); if (s) void act(() => sessionsApi.remove(s.id), "Session deleted"); }}><Trash2 />Yes, delete</Button>
          <Button variant="outline" onClick={() => setConfirm(null)}>Keep it</Button>
        </div>
      </BottomSheet>
    </div>
  );
}

function VoiceTimeline({ turns }: { turns: SessionTurn[] }) {
  const voice = useVoiceState();
  const [busy, setBusy] = useState<number | null>(null);
  const play = async (t: SessionTurn) => {
    if (!t.audio || !voice.playRecorded) return;
    setBusy(t.id);
    try {
      if (voice.state === "speaking") voice.interrupt();
      await voice.playRecorded(await sessionsApi.audio(t.audio.url));
    } catch {
      toast("That reply's audio is not kept any more.");
    } finally {
      setBusy(null);
    }
  };
  const spoken = turns.filter((t) => t.via !== "typed");
  if (!spoken.length) return <p className="m-0 text-sm text-ink-2">Nothing was said out loud in this session.</p>;
  return (
    <ol className="m-0 flex list-none flex-col gap-1.5 p-0">
      {spoken.map((t) => (
        <li key={t.id} className="flex items-start gap-3 rounded-[16px] border border-outline-variant bg-white px-3 py-2">
          <span className="w-16 shrink-0 pt-0.5 text-[12px] tabular-nums text-ink-2">{clock(t.ts)}</span>
          <span className="min-w-0 flex-1">
            <span className="block text-[11px] font-bold uppercase tracking-[.4px] text-primary">{t.role === "student" ? "You" : "Thunai"}{t.audio?.duration_ms ? ` · ${(t.audio.duration_ms / 1000).toFixed(1)} s` : ""}</span>
            <span className="ta block text-[16px]" lang="ta">{t.text}</span>
          </span>
          {t.role !== "student" && t.audio && (
            <Button variant="tonal" size="icon" disabled={busy === t.id || !voice.playRecorded} onClick={() => play(t)} aria-label="Play Thunai's reply"><Play /></Button>
          )}
        </li>
      ))}
    </ol>
  );
}

function SessionView({ id, onDeleted }: { id: string; onDeleted: () => void }) {
  const nav = useNavigate();
  const s = useLoad(() => sessionsApi.get(id), [id]);
  const [extra, setExtra] = useState<SessionTurn[]>([]);
  const [tab, setTab] = useState<"chat" | "voice">("chat");
  const data = s.state === "ok" ? s.data : null;
  const turns = useMemo(() => [...(data?.turns ?? []), ...extra.filter((t) => !data?.turns.some((x) => x.id === t.id))], [data, extra]);
  const lastId = useRef(0);
  lastId.current = turns.length ? turns[turns.length - 1].id : 0;

  // Live session: poll for new turns every 2.5 s.
  useEffect(() => {
    setExtra([]);
    if (!data?.live) return;
    const t = setInterval(async () => {
      try {
        const r = await sessionsApi.turnsSince(id, lastId.current);
        if (r.turns.length) setExtra((x) => [...x, ...r.turns]);
      } catch {
        /* keep the last view */
      }
    }, 2500);
    return () => clearInterval(t);
  }, [id, data?.live]); // eslint-disable-line react-hooks/exhaustive-deps

  if (s.state === "loading") return <div className="h-48 animate-pulse rounded-[24px] bg-surface-mid" />;
  if (!data) return <Soon>{s.state === "error" ? s.message : "This session is not there any more."}</Soon>;
  const saveNote = async () => {
    try {
      await pagesApi.addNote({ title: data.title || "Session", text: [data.summary, ...(data.followups ?? [])].filter(Boolean).join("\n") || turns.map((t) => t.text).join("\n").slice(0, 2000), source: "own" });
      toast.success("Saved to notes");
    } catch (e) {
      toast.error(describeError(e).en);
    }
  };
  return (
    <article className="flex min-w-0 flex-col gap-3">
      <header className="flex flex-col gap-2 rounded-[24px] border border-outline-variant bg-white p-4">
        <div className="flex flex-wrap items-start gap-2">
          <h2 className="min-w-0 flex-1 text-[19px] font-bold">{data.title || "Session"}</h2>
          {data.live && <span className="rounded-full bg-error-container px-2.5 py-1 text-xs font-bold text-on-error-container">Live</span>}
        </div>
        <div className="flex flex-wrap gap-1.5 text-[12px] font-semibold">
          <span className="rounded-full bg-secondary px-2.5 py-1 capitalize text-on-secondary-container">{data.subject || data.kind}</span>
          {(data.units ?? []).map((u) => <span key={u.unit_no} className="rounded-full bg-primary-container px-2.5 py-1 text-on-primary-container">Unit {u.unit_no}{u.title ? ` · ${u.title}` : ""}</span>)}
          <span className="rounded-full bg-surface-mid px-2.5 py-1 text-ink-2">{clock(data.started_at)}{duration(data.duration_s) ? ` · ${duration(data.duration_s)}` : ""} · {turns.length} turns</span>
        </div>
        {data.summary && <p className="m-0 text-[15px] text-ink-2">{data.summary}</p>}
        {data.followups && data.followups.length > 0 && (
          <ul className="m-0 pl-5 text-[14px]">{data.followups.map((f, i) => <li key={i}>{f}</li>)}</ul>
        )}
        {data.ideas_learned && data.ideas_learned.length > 0 && (
          <p className="m-0 text-[13px] text-primary">{data.ideas_learned.length} idea{data.ideas_learned.length > 1 ? "s" : ""} explained in this session</p>
        )}
        <div className="flex flex-wrap gap-2">
          {!data.live && (
            <Button onClick={async () => { try { await sessionsApi.resume(data.id); nav("/app/talk"); } catch (e) { toast.error(describeError(e).en); } }}>
              <RotateCcw />
              Continue this session
            </Button>
          )}
          <Button variant="ghost" onClick={saveNote}><NotebookPen />Save to notes</Button>
          <Button variant="ghost" onClick={async () => { try { await sessionsApi.remove(data.id); toast.success("Session deleted"); onDeleted(); } catch (e) { toast.error(describeError(e).en); } }}><Trash2 />Delete</Button>
        </div>
      </header>
      <div role="tablist" aria-label="Session view" className="grid grid-cols-2 gap-1 rounded-full bg-surface-mid p-1">
        {([["chat", "Chat", MessageCircle], ["voice", "Voice", Volume2]] as const).map(([k, label, Icon]) => (
          <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => setTab(k)} className={cn("flex min-h-11 items-center justify-center gap-1.5 rounded-full text-sm font-semibold", tab === k ? "bg-white text-primary shadow-sm" : "text-ink-2")}>
            <Icon className="size-4" />
            {label}
          </button>
        ))}
      </div>
      {tab === "chat" ? (
        <ul className="m-0 flex list-none flex-col gap-2 p-0" aria-label="Chat">
          {turns.map((t) => {
            const card = t.card ? parseCard(t.card) : null;
            return t.role === "student" ? (
              <li key={t.id} className="flex justify-end">
                <p className="ta m-0 max-w-[85%] rounded-[20px] rounded-br-md bg-primary px-4 py-2 text-[17px] text-white" lang="ta">{t.text}</p>
              </li>
            ) : (
              <li key={t.id} className="flex flex-col items-start gap-2">
                <div className="flex max-w-full items-end gap-2">
                  <ThunaiFace size={26} />
                  <p className="ta m-0 max-w-[85%] rounded-[20px] rounded-bl-md border border-outline-variant bg-white px-4 py-2 text-[17px]" lang="ta">{t.text}</p>
                </div>
                {card?.ok && <AnswerCardView card={card.card} className="w-full max-w-[640px]" />}
              </li>
            );
          })}
          {turns.length === 0 && <li className="text-sm text-ink-2">No words were kept for this session.</li>}
        </ul>
      ) : (
        <VoiceTimeline turns={turns} />
      )}
    </article>
  );
}

export default function Sessions({ live = false }: { live?: boolean }) {
  const nav = useNavigate();
  const { id } = useParams();
  const tablet = useIsTablet();
  const voice = useVoiceState();
  const chat = useChat();
  const suggestions = useSuggestions();
  const [query, setQuery] = useState("");
  const [q, setQ] = useState("");
  const [drawer, setDrawer] = useState(false);
  const [tabs, setTabs] = useState<string[]>(() => openTab(readTabs(), "live"));
  const list = useLoad(() => sessionsApi.list(q), [q]);
  const active = live ? "live" : id ?? "";
  useEffect(() => {
    const t = setTimeout(() => setQ(query.trim().length >= 3 ? query.trim() : ""), 300);
    return () => clearTimeout(t);
  }, [query]);
  useEffect(() => {
    if (active) setTabs((t) => openTab(t, active));
  }, [active]);
  useEffect(() => store.set(TABS_KEY, JSON.stringify(tabs)), [tabs]);

  const data = list.state === "ok" ? list.data : null;
  const all = useMemo(() => [...(data?.pinned ?? []), ...(data?.sessions ?? [])], [data]);
  const titleOf = (t: string) => (t === "live" ? "Now" : all.find((s) => String(s.id) === t)?.title || "Session");
  const liveDot = (t: string) => (t === "live" ? voice.state !== "idle" : !!all.find((s) => String(s.id) === t)?.live);
  const go = (t: string) => {
    setDrawer(false);
    nav(t === "live" ? "/app/talk" : `/app/history/${t}`);
  };
  const newSession = async () => {
    try {
      await sessionsApi.newSession();
    } catch {
      /* the next talk still starts; the server decides */
    }
    voice.stop();
    chat.clear();
    list.reload();
    go("live");
  };

  const listPane = (
    <SessionList list={list.state === "ok" ? list.data : list.state === "loading" ? null : { pinned: [], sessions: [] }} activeId={active} onPick={go} onNew={newSession} reload={list.reload} query={query} setQuery={setQuery} />
  );

  return (
    <div className="grid min-w-0 grid-cols-1 gap-3 md:h-[calc(100dvh-112px)] md:grid-cols-[280px_minmax(0,1fr)]">
      {tablet && <aside aria-label="Sessions" className="hidden min-h-0 md:flex">{listPane}</aside>}
      <div className="flex min-h-0 min-w-0 flex-col gap-2">
        <div className="flex min-w-0 items-center gap-1.5">
          {!tablet && (
            <Button variant="outline" size="icon" onClick={() => setDrawer(true)} aria-label="All sessions"><HistoryIcon /></Button>
          )}
          <div role="tablist" aria-label="Open sessions" className="hscroll no-scrollbar min-w-0 flex-1 gap-1.5">
            {tabs.map((t) => (
              <span key={t} className={cn("inline-flex min-h-11 max-w-[200px] items-center rounded-full border pl-3", t === active ? "border-primary bg-primary-container" : "border-outline-variant bg-white")}>
                <button type="button" role="tab" aria-selected={t === active} onClick={() => go(t)} className="flex min-w-0 items-center gap-1.5 text-[13px] font-semibold">
                  {liveDot(t) && <span className="size-2 shrink-0 rounded-full bg-error" aria-label="live" />}
                  <span className="truncate">{titleOf(t)}</span>
                </button>
                {t !== "live" ? (
                  <button type="button" onClick={() => { setTabs((x) => closeTab(x, t)); if (t === active) go("live"); }} className="grid size-9 shrink-0 place-items-center rounded-full hover:bg-white" aria-label={`Close ${titleOf(t)}`}><X className="size-4" /></button>
                ) : (
                  <span className="w-3" />
                )}
              </span>
            ))}
          </div>
        </div>
        <div className={cn("min-h-0 flex-1", active !== "live" && "overflow-y-auto overscroll-contain")}>
          {active === "live" ? (
            <ChatPanel suggestions={suggestions} floatingDock className="h-[calc(100dvh-170px)] md:h-full" />
          ) : active ? (
            <SessionView id={active} onDeleted={() => { setTabs((x) => closeTab(x, active)); list.reload(); go("live"); }} />
          ) : (
            <Soon>Pick a session on the left, or start a new one.</Soon>
          )}
        </div>
      </div>
      {!tablet && (
        <Dialog.Root open={drawer} onOpenChange={setDrawer}>
          <Dialog.Portal>
            <Dialog.Overlay className="fixed inset-0 z-40 bg-[rgba(24,29,23,.36)]" />
            <Dialog.Content aria-describedby={undefined} className="fixed inset-y-0 left-0 z-50 flex w-[min(340px,88vw)] flex-col rounded-r-[24px] bg-surface p-3 pt-[calc(12px+env(safe-area-inset-top,0px))] shadow-lift outline-none">
              <Dialog.Title className="mb-2 px-1 text-lg font-bold">Sessions</Dialog.Title>
              {listPane}
            </Dialog.Content>
          </Dialog.Portal>
        </Dialog.Root>
      )}
    </div>
  );
}
