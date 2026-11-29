// Messenger-style conversation with Thunai: student bubbles right, Thunai left, captions streaming
// into the bubble as it speaks, typing dots while thinking, answer cards and idea-map leaves
// inline, and a composer that takes typing or talking. The talk dock (orb, state, mute, live
// caption) sits at the bottom of the thread.
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { Hand, Mic, MicOff, NotebookPen, Phone, SendHorizontal, Square } from "lucide-react";
import { toast } from "sonner";
import { describeError } from "@/lib/api";
import type { AnswerCard } from "@/lib/card";
import { store } from "@/lib/hooks";
import { isMissing, pagesApi } from "@/lib/pages";
import { AnswerCardView } from "@/components/AnswerCard";
import { IdeaMap } from "@/components/IdeaMap";
import { CaptionDots, Orb, ORB_LABEL } from "@/components/Orb";
import { Button } from "@/components/ui/button";
import { cn } from "@/components/ui/utils";
import { useSession } from "@/state/session";
import { useVoiceState } from "@/state/voice";
import { useChat } from "./ChatProvider";
import { ThunaiFace } from "@/components/visuals";
import { showPartialAsDots, type ChatMsg } from "./reducer";

export interface Suggestion {
  id: string;
  title_en: string;
  title_ta: string;
}

function EndedCard({ onAgain }: { onAgain: () => void }) {
  return (
    <li className="flex justify-center">
      <div className="flex w-full max-w-[420px] flex-col items-center gap-2 rounded-[22px] border border-outline-variant bg-white p-4 text-center">
        <p className="m-0 font-semibold">Session ended. See you soon!</p>
        <p className="m-0 text-sm text-ink-2">Your chat is saved in Sessions with a short summary.</p>
        <Button type="button" onClick={onAgain}>Start again</Button>
      </div>
    </li>
  );
}

function Bubble({ m, onSimpler, onAgain }: { m: ChatMsg; onSimpler: (id: string) => void; onAgain: () => void }) {
  if (m.role === "thunai" && m.kind === "ended") return <EndedCard onAgain={onAgain} />;
  if (m.role === "student") {
    return (
      <li className="flex justify-end">
        <p className="ta m-0 max-w-[85%] rounded-[22px] rounded-br-md bg-primary px-4 py-2.5 text-[18px] leading-snug text-white" lang="ta">
          {m.text}
        </p>
      </li>
    );
  }
  if (m.kind === "speech") {
    return (
      <li className="flex items-end justify-start gap-2">
        <ThunaiFace state={m.open ? "speaking" : "idle"} size={28} />
        <div className="max-w-[85%] rounded-[22px] rounded-bl-md border border-outline-variant bg-white px-4 py-2.5">
          <p className="ta m-0 text-[19px] leading-relaxed" lang="ta">
            {m.sentences.map((x, i) => (
              <span key={i} className={cn(m.open && i === m.sentences.length - 1 && "text-ink", !(m.open && i === m.sentences.length - 1) && "text-ink")}>
                {i > 0 ? " " : ""}
                {x}
              </span>
            ))}
          </p>
          {m.stopped && <p className="m-0 mt-1 text-xs text-ink-2">Stopped</p>}
        </div>
      </li>
    );
  }
  if (m.kind === "card") {
    return (
      <li className="flex flex-col items-start gap-2">
        {m.pending && (
          <div className="rounded-[22px] rounded-bl-md border border-outline-variant bg-white px-4 py-3">
            <CaptionDots />
          </div>
        )}
        {m.error && <p className="m-0 rounded-[18px] bg-error-container px-4 py-2.5 text-on-error-container">{m.error}</p>}
        {m.refusal === "distress" && <DistressCard service="Tele-MANAS" helpline="14416" />}
        {m.refusal && m.refusal !== "distress" && <p className="m-0 rounded-[18px] border border-outline-variant bg-white px-4 py-2.5 text-ink-2">I can't help with that one. Ask me about your lessons.</p>}
        {m.card && !m.pending && (
          <>
            <AnswerCardView card={m.card} className="w-full max-w-[640px]" />
            <div className="flex flex-wrap gap-2">
              {m.question && m.card.level < 4 && !m.card.fallback && (
                <Button variant="tonal" onClick={() => onSimpler(m.id)}>
                  Simpler please
                </Button>
              )}
              <Button variant="ghost" onClick={() => saveNote(m.question || m.card!.title, m.card!)}>
                <NotebookPen />
                Save to notes
              </Button>
            </div>
          </>
        )}
      </li>
    );
  }
  if (m.kind === "ideas") {
    return (
      <li className="w-full max-w-[640px] rounded-[22px] border border-outline-variant bg-white p-3">
        <p className="m-0 mb-2 text-sm font-semibold">
          {m.title}
          {m.page ? ` · page ${m.page}` : ""}
        </p>
        <IdeaMap ideas={m.leaves} />
      </li>
    );
  }
  if (m.code === "distress") return <li><DistressCard service="Tele-MANAS" helpline="14416" /></li>;
  return <li className="text-center text-xs text-ink-2">{m.text}</li>;
}

async function saveNote(question: string, card: AnswerCard) {
  try {
    await pagesApi.addNote({ title: card.title || question, card, source: "doubt" });
    toast.success("Saved to notes");
  } catch (err) {
    toast(isMissing(err) ? "Notes are coming soon" : describeError(err).en);
  }
}

function DistressCard({ service, helpline }: { service: string; helpline: string }) {
  return (
    <div role="alert" className="flex w-full max-w-[520px] flex-col gap-2 rounded-[22px] border-2 border-tertiary bg-white p-4">
      <p className="ta m-0 text-[19px] font-semibold" lang="ta">நீ தனியா இல்லை.</p>
      <p className="m-0 text-sm text-ink-2">You are not alone. Talk to an elder you trust, or call {service}.</p>
      <a href={`tel:${helpline}`} className="inline-flex min-h-12 items-center justify-center gap-2 rounded-[16px] bg-tertiary px-4 font-bold text-white">
        <Phone className="size-5" />
        {service} {helpline}
      </a>
    </div>
  );
}

export function ChatPanel({ suggestions = [], className, floatingDock = false }: { suggestions?: Suggestion[]; className?: string; floatingDock?: boolean }) {
  const { state, ask, simpler } = useChat();
  const v = useVoiceState();
  const { me } = useSession();
  const nav = useNavigate();
  const [text, setText] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const live = v.partial || state.partial;
  const listening = v.state === "listening" || v.state === "teaching";
  const hearing = !!v.hearing;
  const showLive = listening && (hearing || !!live) && store.get("kt.captions") !== "off";
  const dots = showPartialAsDots(state);

  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [state.messages.length, state.messages[state.messages.length - 1], live, state.thinking]); // eslint-disable-line react-hooks/exhaustive-deps

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const q = text.trim();
    if (!q) return;
    setText("");
    void ask(q);
  };
  const onMic = () => {
    if (v.state === "speaking") return v.interrupt();
    if (v.state === "idle") return v.start();
    return v.stop();
  };
  const label = v.connecting ? { en: "Connecting…", ta: "இணைக்கிறேன்…" } : hearing ? { en: "Hearing you", ta: "கேட்கிறேன்" } : ORB_LABEL[v.state];
  const empty = state.messages.length === 0;

  return (
    <section aria-label="Conversation with Thunai" className={cn("flex min-h-0 flex-col overflow-hidden rounded-[28px] bg-white shadow-soft", className)}>
      <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-3 py-4 sm:px-4" aria-live="polite">
        {empty && (
          <div className="flex flex-col items-center gap-3 px-2 py-6 text-center">
            <Orb state={v.state} size={88} level={v.level} hearing={hearing} />
            <p className="ta m-0 text-[20px] font-semibold" lang="ta">
              வணக்கம்{me ? ` ${me.display_name.split(" ")[0]}` : ""}! என்ன படிக்கலாம்?
            </p>
            <p className="m-0 text-sm text-ink-2">Talk to Thunai or type your doubt. Tamil, English or a mix.</p>
            {suggestions.length > 0 && (
              <div className="flex max-w-full flex-wrap justify-center gap-2" aria-label="Suggested topics">
                {suggestions.slice(0, 3).map((s) => (
                  <button key={s.id} type="button" onClick={() => nav(`/app/lesson?topic=${encodeURIComponent(s.id)}`)} className="ta min-h-10 max-w-full truncate rounded-full border border-outline-variant bg-surface-low px-3.5 text-[15px]" lang="ta" title={s.title_en}>
                    {s.title_ta}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
        <ul className="m-0 flex list-none flex-col gap-2.5 p-0">
          {state.messages.map((m) => (
            <Bubble key={m.id} m={m} onSimpler={simpler} onAgain={() => { void v.start(); }} />
          ))}
          {showLive && (
            <li className="flex justify-end">
              {live && !dots ? (
                <p className="ta m-0 max-w-[85%] rounded-[22px] rounded-br-md bg-primary/70 px-4 py-2.5 text-[18px] text-white" lang="ta">
                  {live}
                </p>
              ) : (
                <span className="rounded-[22px] rounded-br-md bg-primary-container px-4 py-1">
                  <CaptionDots />
                </span>
              )}
            </li>
          )}
          {state.thinking && (
            <li className="flex justify-start">
              <span className="rounded-[22px] rounded-bl-md border border-outline-variant bg-white px-4 py-1" aria-label="Thunai is thinking">
                <CaptionDots />
              </span>
            </li>
          )}
        </ul>
        <div ref={end} />
      </div>

      <div className={cn("shrink-0 border-t border-outline-variant bg-surface-low px-3 pb-3 pt-2", floatingDock && "pb-[calc(var(--bar-h)+28px+env(safe-area-inset-bottom,0px))] md:pb-3")}>
        <div className="mb-2 flex min-h-11 items-center gap-2.5">
          <ThunaiFace state={v.state} level={v.level} hearing={hearing} size={36} />
          <div className="min-w-0 flex-1">
            <span className="block text-xs font-bold uppercase tracking-[.5px] text-primary">{label.en}</span>
            <span className="ta block truncate text-[13px] text-ink-2" lang="ta">
              {v.keyNotSet ? "Voice is off on this server. You can still type." : label.ta}
            </span>
          </div>
          {v.state === "speaking" ? (
            <Button variant="outline" size="icon" onClick={v.interrupt} aria-label="Interrupt">
              <Hand />
            </Button>
          ) : (
            <Button variant="outline" size="icon" onClick={() => v.stop()} aria-label={listening ? "Mute the mic" : "Mic is off"} disabled={!listening}>
              {listening ? <MicOff /> : <Mic />}
            </Button>
          )}
        </div>
        <form onSubmit={submit} className="flex items-center gap-2">
          <input
            className="ta h-12 min-w-0 flex-1 rounded-full border-[1.5px] border-outline bg-white px-4 text-[16px] outline-none focus:border-primary"
            lang="ta"
            placeholder="Type your doubt…"
            aria-label="Type your doubt"
            value={text}
            maxLength={500}
            onChange={(e) => setText(e.target.value)}
          />
          {text.trim() ? (
            <Button type="submit" size="icon" aria-label="Send">
              <SendHorizontal />
            </Button>
          ) : (
            <Button type="button" size="icon" onClick={onMic} aria-label={v.state === "idle" ? "Talk" : "Stop"} aria-pressed={v.state !== "idle"}>
              {v.state === "idle" ? <Mic /> : <Square className="size-4" fill="currentColor" />}
            </Button>
          )}
        </form>
      </div>
    </section>
  );
}
