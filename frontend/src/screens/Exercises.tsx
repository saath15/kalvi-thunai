// Book exercises, practised with a friend: pick the unit and the part, then go question by
// question (components/ExercisePractice.tsx checks each answer through POST /api/exercises/check).
// A doubt about a question goes to POST /api/explain with the question text and its options.
// Routes: GET /api/exercises (catalog, with today's practised ideas), docs/api-practice.md.
import { Link } from "react-router-dom";
import { useEffect, useRef, useState } from "react";
import { PencilLine, Sparkles, VolumeX } from "lucide-react";
import { AnswerCardView } from "@/components/AnswerCard";
import { ExercisePractice, type PracticeQuestion } from "@/components/ExercisePractice";
import { GlassCard, Soon } from "@/components/glass";
import { Switch } from "@/components/ui/switch";
import { cn } from "@/components/ui/utils";
import { cardFromExplain } from "@/chat/ChatProvider";
import { describeError, request } from "@/lib/api";
import type { AnswerCard } from "@/lib/card";
import { mergeIdeas, type PractisedIdea } from "@/lib/exercise";
import { store, useLoad } from "@/lib/hooks";
import { useSession } from "@/state/session";
import { useVoiceState } from "@/state/voice";
import { friendlyError } from "@/lib/errors";

export interface ExerciseUnit { unit_no: number; parts: number; questions: number; pages?: number[] }
export interface ExercisePart { part_no: number; title: string; kind: string; questions: number }
export interface ExerciseQ { q_no: number; question: string; options: string[]; page: number }
export type ExerciseMatch = PracticeQuestion;
type Unavailable = { available: false; reason?: string };

// docs/api-practice.md: GET /api/exercises (units), ?unit= (parts), ?unit=&part= (questions).
export const exercisesApi = {
  units: () => request<({ available: true; units: ExerciseUnit[]; practised_today?: PractisedIdea[] }) | Unavailable>("/api/exercises"),
  parts: (unit: number) => request<({ available: true; parts: ExercisePart[] }) | Unavailable>(`/api/exercises?unit=${unit}`),
  questions: (unit: number, part: number) =>
    request<({ available: true; title: string; kind: string; options: string[]; questions: ExerciseQ[] }) | Unavailable>(`/api/exercises?unit=${unit}&part=${part}`),
};
/** The question as asked to the explain API: the text plus lettered options. Exported for tests. */
export function explainQuestion(m: { question: string; options: string[] }): string {
  const opts = (m.options || []).map((o, i) => `(${String.fromCharCode(97 + i)}) ${o}`).join(" ");
  return `${m.question}${opts ? ` ${opts}` : ""}`.slice(0, 500);
}

const Chip = ({ on, onClick, title, children }: { on: boolean; onClick: () => void; title?: string; children: React.ReactNode }) => (
  <button type="button" aria-pressed={on} onClick={onClick} title={title} className={cn("min-h-11 max-w-full rounded-[22px] border px-3.5 py-1.5 text-left text-[14px] font-semibold", on ? "border-transparent bg-primary text-white" : "border-outline-variant bg-white text-ink")}>
    <span className="line-clamp-2">{children}</span>
  </button>
);

const STATUS: Record<PractisedIdea["status"], string> = { covered: "got it", partly: "getting there", missing: "practise again" };

/** Quiet mode is remembered per student on this device. */
export const quietKey = (profileId: string | number | undefined) => `kt.exercises.quiet.${profileId ?? "anon"}`;

export default function Exercises() {
  const voice = useVoiceState();
  const { me } = useSession();
  const [quiet, setQuietState] = useState(() => store.get(quietKey(me?.id)) === "1");
  useEffect(() => setQuietState(store.get(quietKey(me?.id)) === "1"), [me?.id]);
  const setQuiet = (on: boolean) => {
    setQuietState(on);
    store.set(quietKey(me?.id), on ? "1" : "0");
    if (on && voice.state !== "idle") voice.stop();
  };
  const units = useLoad(() => exercisesApi.units(), []);
  const [unit, setUnit] = useState<ExerciseUnit | null>(null);
  const parts = useLoad(() => (unit ? exercisesApi.parts(unit.unit_no) : Promise.resolve(null)), [unit?.unit_no]);
  const [part, setPart] = useState<ExercisePart | null>(null);
  const qs = useLoad(() => (unit && part ? exercisesApi.questions(unit.unit_no, part.part_no) : Promise.resolve(null)), [unit?.unit_no, part?.part_no], { live: false });
  const [qi, setQi] = useState(0);
  const [outcomes, setOutcomes] = useState<Record<number, "right" | "tried">>({});
  const [ideas, setIdeas] = useState<PractisedIdea[]>([]);
  const [card, setCard] = useState<AnswerCard | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const practiceRef = useRef<HTMLDivElement>(null);

  const u = units.state === "ok" ? units.data : null;
  const ps = parts.state === "ok" && parts.data && parts.data.available ? parts.data.parts : [];
  const q = qs.state === "ok" && qs.data && qs.data.available ? qs.data : null;
  // phones and tablets: the question sits below the picker, so bring it into view
  useEffect(() => {
    if (part && q && window.innerWidth < 1280) practiceRef.current?.scrollIntoView?.({ block: "start" });
  }, [part?.part_no, !!q]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (u && u.available) setIdeas((prev) => mergeIdeas(prev, u.practised_today));
  }, [u]);

  const current: PracticeQuestion | null =
    q && unit && part && q.questions[qi]
      ? { unit_no: unit.unit_no, part_no: part.part_no, part_title: q.title, kind: q.kind, q_no: q.questions[qi].q_no, question: q.questions[qi].question, options: q.questions[qi].options.length ? q.questions[qi].options : q.options, page: q.questions[qi].page }
      : null;

  const pickPart = (p: ExercisePart | null) => {
    if (p && !part && !quiet) voice.playClip?.("practice");
    setPart(p);
    setQi(0);
    setOutcomes({});
    setCard(null);
  };
  // A doubt is explained from THIS exercise's own row on the server (never a search on its stem).
  const doubt = async (m: PracticeQuestion, text: string) => {
    setBusy(true);
    setErr(null);
    try {
      const body = { question: text || explainQuestion(m), exercise: { unit_no: m.unit_no, part_no: m.part_no, q_no: m.q_no } };
      const r = await cardFromExplain(text || m.question, () => request<unknown>("/api/explain", { method: "POST", body }));
      setCard(r.card);
    } catch (e) {
      setErr(describeError(e).en);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <div className="flex shrink-0 flex-wrap items-start gap-3">
        <div className="min-w-0 flex-1">
          <h1 className="text-2xl font-bold">Exercises</h1>
          <p className="m-0 mt-0.5 text-sm text-ink-2">Practise the questions from your book with Thunai. Take your time: a hint comes when you need one.</p>
        </div>
        <label className="inline-flex min-h-11 shrink-0 cursor-pointer items-center gap-2 rounded-full border border-outline-variant bg-white px-3 text-[14px] font-semibold text-ink">
          <VolumeX className="size-4" aria-hidden />
          Quiet mode
          <Switch checked={quiet} onCheckedChange={setQuiet} aria-label="Quiet mode" />
        </label>
      </div>
      {units.state === "loading" ? (
        <div className="h-24 animate-pulse rounded-[24px] bg-surface-mid motion-reduce:animate-none" />
      ) : units.state !== "ok" ? (
        <Soon>{units.state === "error" ? units.message : friendlyError("generic")}</Soon>
      ) : !u || !u.available ? (
        <Soon>No book exercises here. You can ask Thunai about any exercise: <Link to="/app/doubt" className="font-semibold text-primary underline">Ask a doubt</Link>.</Soon>
      ) : (
        <div className="grid min-w-0 grid-cols-1 gap-3 xl:grid-cols-[minmax(300px,380px)_minmax(0,1fr)]">
          <div className="flex min-w-0 flex-col gap-3">
            <GlassCard title="Pick a part" icon={PencilLine}>
              <p className="m-0 text-xs font-bold uppercase tracking-[.4px] text-ink-2">Unit</p>
              <div className="flex flex-wrap gap-2">
                {u.units.map((x) => (
                  <Chip key={x.unit_no} on={unit?.unit_no === x.unit_no} onClick={() => { setUnit(x); pickPart(null); }}>
                    Unit {x.unit_no}
                  </Chip>
                ))}
              </div>
              {unit && ps.length > 0 && (
                <>
                  <p className="m-0 text-xs font-bold uppercase tracking-[.4px] text-ink-2">Part</p>
                  <div className="flex flex-wrap gap-2">
                    {ps.map((p) => (
                      <Chip key={p.part_no} on={part?.part_no === p.part_no} onClick={() => pickPart(p)} title={p.title}>
                        {p.part_no}. {p.title}
                      </Chip>
                    ))}
                  </div>
                </>
              )}
            </GlassCard>
            <GlassCard title="Ideas practised today" icon={Sparkles}>
              {ideas.length === 0 ? (
                <p className="m-0 text-[14px] text-ink-2">The ideas you practise show here.</p>
              ) : (
                <ul className="m-0 flex list-none flex-col gap-1.5 p-0" data-testid="ideas-today">
                  {ideas.map((i) => (
                    <li key={i.idea_id} className="flex items-start gap-2 text-[14px] text-ink">
                      <span className={cn("mt-1.5 size-2 shrink-0 rounded-full", i.status === "covered" ? "bg-primary" : i.status === "partly" ? "bg-secondary-foreground" : "bg-amber")} aria-hidden />
                      <span className="min-w-0 flex-1">{i.text}</span>
                      <span className="shrink-0 text-[12px] font-semibold text-ink-2">{STATUS[i.status]}</span>
                    </li>
                  ))}
                </ul>
              )}
            </GlassCard>
          </div>
          <div ref={practiceRef} className="flex min-w-0 scroll-mt-20 flex-col gap-3">
            {err && <Soon>{err}</Soon>}
            {!current && <Soon>{unit ? "Now pick a part. We'll go one question at a time." : "Pick a unit to start."}</Soon>}
            {current && q && (
              <ExercisePractice
                q={current}
                index={qi}
                count={q.questions.length}
                outcomes={outcomes}
                onOutcome={(i, o) => setOutcomes((prev) => (prev[i] === "right" ? prev : { ...prev, [i]: o }))}
                onJump={(i) => { setQi(Math.max(0, Math.min(q.questions.length - 1, i))); setCard(null); }}
                onIdeas={(next) => setIdeas((prev) => mergeIdeas(prev, next))}
                onDoubt={doubt}
                doubtBusy={busy}
                quiet={quiet}
              />
            )}
            {card && <AnswerCardView card={card} />}
          </div>
        </div>
      )}
    </>
  );
}
