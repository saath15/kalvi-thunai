// One book exercise, practised with a friend. Works fully by hand: tapping an option card only
// highlights it (change it any time), "Check answer" sends it; written questions have a text box.
// Voice mixes in: saying "b", "second one" or the option's words selects it and still waits for
// "check" (said or tapped). Right: "Semma!" and why, from the book. Wrong: a kind line, then
// Hint, Try again or Explain; the second wrong try brings the explanation and a teach-back prompt.
// "I don't know" any time: a hint first, then the explanation. No timer, no score.
import { useEffect, useReducer, useRef, useState } from "react";
import { motion, useReducedMotion } from "motion/react";
import { ArrowRight, BookOpen, Check, HelpCircle, Lightbulb, MessageCircleQuestion, Mic, PartyPopper, RotateCcw, SkipForward, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/components/ui/utils";
import { describeError } from "@/lib/api";
import { bodyFor, canAnswer, checkApi, dots, initialPractice, LETTERS, matchSpoken, practiceReducer, stillOpen, type CheckResult, type Dot, type PractisedIdea } from "@/lib/exercise";
import { setScreenDetail } from "@/state/screen";
import { useVoiceState } from "@/state/voice";

export interface PracticeQuestion { unit_no: number; part_no: number; part_title: string; kind: string; q_no: number; question: string; options: string[]; page: number }

interface Props {
  q: PracticeQuestion;
  index: number;
  count: number;
  outcomes: Record<number, "right" | "tried">;
  onOutcome(index: number, o: "right" | "tried"): void;
  onJump(index: number): void;
  onIdeas(ideas: PractisedIdea[] | undefined): void;
  /** a typed doubt about this question (empty: explain the question itself) */
  onDoubt(q: PracticeQuestion, text: string): void;
  doubtBusy?: boolean;
  /** Quiet mode: text cards only, the mic opens only when tapped */
  quiet?: boolean;
  /** tests only: the check call */
  check?: typeof checkApi;
}

const DOT_CLASS: Record<Dot, string> = {
  right: "bg-primary border-primary",
  tried: "bg-amber-container border-amber",
  current: "bg-white border-primary ring-2 ring-primary/40",
  todo: "bg-white border-outline-variant",
};
const DOT_LABEL: Record<Dot, string> = { right: "done", tried: "practised", current: "this one", todo: "not yet" };

export function ExercisePractice({ q, index, count, outcomes, onOutcome, onJump, onIdeas, onDoubt, doubtBusy, quiet = false, check = checkApi }: Props) {
  const [s, dispatch] = useReducer(practiceReducer, initialPractice);
  const voice = useVoiceState();
  const reduce = useReducedMotion();
  const [listening, setListening] = useState<"answer" | "teach" | null>(null);
  const [asking, setAsking] = useState(false);
  const [doubt, setDoubt] = useState("");
  const feedback = useRef<HTMLDivElement>(null);
  const mcq = q.options.length > 0;
  const canVoice = !!voice.listenOnce && !voice.keyNotSet;
  const key = `${q.unit_no}.${q.part_no}.${q.q_no}`;

  useEffect(() => {
    dispatch({ type: "reset" });
    setAsking(false);
    setDoubt("");
  }, [key]);

  // what is on screen, for the voice ("indha question-ku answer enna?")
  useEffect(() => {
    const picked = s.selected != null ? `${LETTERS[s.selected]}) ${q.options[s.selected]}` : s.text.trim().slice(0, 160);
    setScreenDetail({
      subject: "science", unit_no: q.unit_no, page: q.page,
      exercise: { id: key, part: q.part_title, q_no: q.q_no, text: q.question, options: q.options.map((o, i) => `${LETTERS[i]}) ${o}`), selected: picked || undefined, attempts: s.tried.length + (s.phase === "right" ? 1 : 0) },
    });
  }, [key, s.selected, s.text, s.tried.length, s.phase]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => () => setScreenDetail({ exercise: null }), []);

  // send the pending step; the reducer decides what comes next from the reply
  useEffect(() => {
    if (s.phase !== "checking") return;
    let live = true;
    check(bodyFor(s, q))
      .then((r: CheckResult) => {
        if (!live) return;
        dispatch({ type: "result", result: r });
        onIdeas(r.practised_today);
        if (r.verdict === "right") onOutcome(index, "right");
        else if (r.kind === "judged" || r.explanation) onOutcome(index, "tried");
      })
      .catch((e) => live && dispatch({ type: "failed", message: describeError(e).en }));
    return () => {
      live = false;
    };
  }, [s.phase]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (s.result && s.phase !== "checking") feedback.current?.scrollIntoView?.({ block: "nearest", behavior: reduce ? "auto" : "smooth" });
  }, [s.result, s.phase, reduce]);

  const sayAnswer = async () => {
    if (!voice.listenOnce) return;
    setListening("answer");
    try {
      const said = await voice.listenOnce({ keyterms: q.options.slice(0, 4), timeoutMs: 12000 });
      const m = matchSpoken(said, mcq ? q.options : []);
      if (m?.kind === "help") dispatch({ type: "help" });
      else if (m?.kind === "check") dispatch({ type: "submit" });
      else if (m?.kind === "option") dispatch({ type: "select", index: m.index });
      else if (!mcq && said.trim()) dispatch({ type: "type", text: said });
    } catch {
      /* no voice right now: tapping still works */
    } finally {
      setListening(null);
    }
  };
  const teachBack = async () => {
    if (!voice.listenOnce || voice.keyNotSet) return;
    setListening("teach");
    try {
      dispatch({ type: "teach_back", text: await voice.listenOnce({ timeoutMs: 20000 }) });
    } catch {
      /* nothing heard */
    } finally {
      setListening(null);
    }
  };

  const r = s.result;
  const busy = s.phase === "checking";
  const open = canAnswer(s);
  const showExplain = r && (s.phase === "explained" || s.phase === "unsure" || (s.phase === "right" && !!r.explanation));
  const done = !!r && !stillOpen(s) && !busy;

  return (
    <section data-card aria-label="Exercise" className="flex min-w-0 flex-col gap-3 rounded-[24px] border border-white/70 bg-white/80 p-4 shadow-soft backdrop-blur-md">
      <header className="flex flex-wrap items-center gap-2">
        <h2 className="m-0 min-w-0 flex-1 text-[17px] font-bold" data-testid="q-of">
          Question {index + 1} of {count}
        </h2>
        <span className="inline-flex min-h-8 items-center gap-1 rounded-full bg-primary-container px-3 text-[13px] font-semibold text-on-primary-container">
          <BookOpen className="size-4" aria-hidden />
          Unit {q.unit_no} · page {q.page}
        </span>
      </header>
      <p className="m-0 text-[13px] text-ink-2">{q.part_title}</p>
      <ol aria-label="Questions in this part" className="m-0 flex list-none flex-wrap gap-1.5 p-0">
        {dots(count, index, outcomes).map((d, i) => (
          <li key={i}>
            <button type="button" onClick={() => onJump(i)} aria-label={`Question ${i + 1}, ${DOT_LABEL[d]}`} aria-current={d === "current" ? "step" : undefined} className="grid size-7 place-items-center rounded-full">
              <span className={cn("block size-3.5 rounded-full border-2", DOT_CLASS[d])} />
            </button>
          </li>
        ))}
      </ol>

      <p className="ta m-0 text-[20px] font-medium leading-relaxed" lang="ta" id={`q-${key}`}>
        {q.question}
      </p>

      {mcq ? (
        <div role="radiogroup" aria-labelledby={`q-${key}`} className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          {q.options.map((o, i) => {
            const on = s.selected === i;
            const tried = s.tried.includes(i);
            const isRight = s.phase === "right" && on;
            return (
              <button
                key={i}
                type="button"
                role="radio"
                aria-checked={on}
                data-option={LETTERS[i]}
                disabled={!open || busy}
                onClick={() => dispatch({ type: "select", index: i })}
                className={cn(
                  "relative flex min-h-16 w-full min-w-0 items-center gap-3 rounded-[18px] border-2 bg-white px-3 py-2.5 text-left text-[17px] transition-colors focus-visible:outline-3 focus-visible:outline-offset-2 focus-visible:outline-primary",
                  on ? "border-primary bg-primary-container text-on-primary-container" : "border-outline-variant text-ink hover:border-primary/60 hover:bg-surface-low",
                  tried && !on && "border-dashed bg-surface-low text-ink-2",
                  (!open || busy) && !on && "cursor-default",
                )}
              >
                <span className={cn("grid size-9 shrink-0 place-items-center rounded-full text-[16px] font-bold", on ? "bg-primary text-white" : "bg-surface-mid text-ink")}>{LETTERS[i]}</span>
                <span className="ta min-w-0 flex-1 break-words" lang="ta">{o}</span>
                {tried && !on && <span className="shrink-0 text-[12px] font-semibold text-ink-2">tried</span>}
                {isRight && <Check className="size-5 shrink-0 text-primary" aria-hidden />}
              </button>
            );
          })}
        </div>
      ) : (
        <label className="flex flex-col gap-1">
          <span className="text-[13px] font-semibold text-ink-2">Your answer (type it{canVoice ? ", or tap the mic and say it" : ""})</span>
          <textarea
            value={s.text}
            disabled={!open || busy}
            onChange={(e) => dispatch({ type: "type", text: e.target.value })}
            rows={q.kind === "answer" ? 3 : 1}
            maxLength={500}
            aria-label="Your answer"
            className="ta min-h-12 w-full resize-y rounded-[16px] border-2 border-outline-variant bg-white px-3 py-2 text-[17px] text-ink outline-none focus:border-primary"
            lang="ta"
          />
        </label>
      )}

      {stillOpen(s) && (
        <div className="flex flex-wrap items-center gap-2" data-testid="actions">
          {open && (
            <Button onClick={() => dispatch({ type: "submit" })} disabled={busy || (s.selected == null && !s.text.trim())}>
              <Check />
              Check answer
            </Button>
          )}
          {s.phase === "wrong" && (
            <Button onClick={() => dispatch({ type: "try_again" })}>
              <RotateCcw />
              Try again
            </Button>
          )}
          {!(s.hintShown && r?.hint) && (
            <Button variant="tonal" onClick={() => dispatch({ type: "hint" })} disabled={busy}>
              <Lightbulb />
              Hint
            </Button>
          )}
          <Button variant="outline" onClick={() => dispatch({ type: "explain" })} disabled={busy}>
            <Sparkles />
            Explain
          </Button>
          {canVoice && open && (
            <Button variant="outline" onClick={sayAnswer} disabled={busy || !!listening} aria-label="Say your answer">
              <Mic />
              {listening === "answer" ? "Listening…" : "Say it"}
            </Button>
          )}
          {s.phase === "answering" && (
            <Button variant="ghost" onClick={() => dispatch({ type: "help" })} disabled={busy}>
              <HelpCircle />
              I don't know
            </Button>
          )}
        </div>
      )}
      {busy && <div className="linear-progress w-40" role="progressbar" aria-label="Checking" />}
      {s.error && <p role="alert" className="m-0 rounded-2xl bg-surface-low px-3 py-2 text-[14px] text-ink">{s.error}</p>}

      <div ref={feedback} aria-live="polite" className="flex flex-col gap-2">
        {r && s.phase === "right" && (
          <motion.div
            data-feedback="right"
            initial={reduce ? false : { scale: 0.92, opacity: 0 }}
            animate={{ scale: 1, opacity: 1 }}
            transition={{ type: "spring", duration: 0.45, bounce: 0.35 }}
            className="flex items-start gap-3 rounded-[20px] bg-primary px-4 py-3 text-white"
          >
            <PartyPopper className="mt-0.5 size-6 shrink-0" aria-hidden />
            <div className="min-w-0">
              <p className="m-0 text-[19px] font-bold">{r.celebrate_line || "Semma!"}</p>
              {r.why && <p className="ta m-0 mt-1 text-[16px]" lang="ta">{r.why}{r.page ? ` (page ${r.page})` : ""}</p>}
            </div>
          </motion.div>
        )}
        {r && (s.phase === "wrong" || s.phase === "retry") && (
          <div data-feedback={s.hintShown && r.hint ? "hint" : "kind"} className="flex flex-col gap-2 rounded-[20px] bg-amber-container px-4 py-3 text-on-amber-container">
            {r.kind_line && <p className="ta m-0 text-[16px] font-semibold" lang="ta">{r.kind_line}</p>}
            {s.hintShown && r.hint && (
              <p className="ta m-0 flex items-start gap-2 text-[16px]" lang="ta" data-testid="hint">
                <Lightbulb className="mt-0.5 size-5 shrink-0" aria-hidden />
                <span className="min-w-0">{r.hint}</span>
              </p>
            )}
            {s.phase === "retry" && <p className="m-0 text-[13px] font-semibold">One more try. Take your time.</p>}
          </div>
        )}
        {r && showExplain && (
          <div data-feedback="explanation" className="flex flex-col gap-2 rounded-[20px] border border-outline-variant bg-white px-4 py-3">
            {s.phase !== "right" && r.kind_line && <p className="ta m-0 text-[16px] font-semibold text-ink" lang="ta">{r.kind_line}</p>}
            {s.phase !== "right" && r.why && <p className="ta m-0 text-[16px] text-ink" lang="ta">{r.why}{r.page ? ` (page ${r.page})` : ""}</p>}
            <p className="ta m-0 text-[17px] leading-relaxed text-ink" lang="ta">{r.explanation}</p>
            {r.figure?.length > 0 && (
              <div className="flex flex-wrap gap-2">
                {r.figure.map((f) => (
                  <figure key={f.url} className="m-0 max-w-full">
                    <img src={f.url} alt={`Figure from page ${f.page} of your book`} className="max-h-56 max-w-full rounded-[14px] border border-outline-variant" loading="lazy" />
                    <figcaption className="text-[12px] text-ink-2">Page {f.page}</figcaption>
                  </figure>
                ))}
              </div>
            )}
          </div>
        )}
        {r && showExplain && r.teach_back_prompt && (
          <div data-feedback="teach-back" className="flex flex-wrap items-center gap-3 rounded-[20px] bg-primary px-4 py-3 text-white">
            <p className="ta m-0 min-w-0 flex-1 text-[17px]" lang="ta">{r.teach_back_prompt}</p>
            {canVoice && (
              <Button variant="tonal" onClick={teachBack} disabled={!!listening}>
                <Mic />
                {listening === "teach" ? "Listening…" : "Say it back"}
              </Button>
            )}
            {!canVoice && <span className="text-[13px] font-semibold">Say it out loud, or write it in your notebook.</span>}
            {s.teachBack && <p className="ta m-0 w-full rounded-[14px] bg-white/15 px-3 py-2 text-[15px]" lang="ta">You said: {s.teachBack}</p>}
          </div>
        )}
      </div>

      {asking && (
        <form
          className="flex flex-col gap-2 rounded-[20px] bg-surface-low px-3 py-3"
          onSubmit={(e) => {
            e.preventDefault();
            onDoubt(q, doubt.trim());
          }}
        >
          <label className="flex flex-col gap-1">
            <span className="text-[13px] font-semibold text-ink-2">Ask Thunai about this question</span>
            <textarea value={doubt} onChange={(e) => setDoubt(e.target.value)} rows={2} maxLength={300} placeholder="What is not clear? (empty: explain the question)" className="ta w-full rounded-[14px] border-2 border-outline-variant bg-white px-3 py-2 text-[16px] text-ink outline-none focus:border-primary" lang="ta" />
          </label>
          <div className="flex gap-2">
            <Button type="submit" disabled={doubtBusy}>{doubtBusy ? "Thinking…" : "Ask"}</Button>
            <Button type="button" variant="ghost" onClick={() => setAsking(false)}>Close</Button>
          </div>
        </form>
      )}

      <div className="flex flex-wrap items-center gap-2 border-t border-outline-variant pt-3">
        {!asking && (
          <Button variant="ghost" onClick={() => setAsking(true)}>
            <MessageCircleQuestion />
            Ask Thunai about this
          </Button>
        )}
        <span className="flex-1" />
        {index + 1 < count &&
          (done ? (
            <Button key="next" onClick={() => onJump(index + 1)}>
              Next
              <ArrowRight />
            </Button>
          ) : (
            <Button key="skip" variant="outline" onClick={() => onJump(index + 1)} disabled={busy}>
              <SkipForward />
              Skip
            </Button>
          ))}
      </div>
      {quiet && <span className="sr-only">Quiet mode is on: Thunai will not speak here.</span>}
    </section>
  );
}
