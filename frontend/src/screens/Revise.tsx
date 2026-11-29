// Revise / Quiz me (docs/api-practice.md): one question at a time from GET /api/quiz, built from
// the student's own book packs (weak ideas, due revisits, recent topics). Tap an option; POST
// /api/quiz/answer scores it, records progress and may schedule revisits. No language model.
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { BUCKETS, bucketLabel, chartsApi } from "@/lib/charts";
import { ArrowRight, Check, RefreshCw, X } from "lucide-react";
import { Ring, Soon, GlassCard } from "@/components/glass";
import { Button } from "@/components/ui/button";
import { cn } from "@/components/ui/utils";
import { describeError, request } from "@/lib/api";
import { useLoad } from "@/lib/hooks";
import { useT } from "@/i18n";
import { useVoiceState } from "@/state/voice";
import { friendlyError } from "@/lib/errors";
import { useTalkAbout } from "@/lib/talkAbout";

export interface QuizOption { id: string; text_en?: string | null; text_ta?: string | null }
export interface QuizQuestion {
  id: string;
  type: string;
  topic_id: string;
  topic_title_en?: string | null;
  topic_title_ta?: string | null;
  page?: number | null;
  prompt_en?: string | null;
  prompt_ta?: string | null;
  options: QuizOption[];
}
export interface QuizResult {
  correct: boolean;
  correct_option: string;
  explanation_en?: string | null;
  explanation_ta?: string | null;
  page?: number | null;
  revisit_scheduled?: boolean;
}

export const quizApi = {
  questions: (count = 5) => request<{ count: number; source: string; questions: QuizQuestion[] }>(`/api/quiz?count=${count}`),
  answer: (question_id: string, choice: string) => request<QuizResult>("/api/quiz/answer", { method: "POST", body: { question_id, choice } }),
};

const SOURCE: Record<string, string> = { weak: "from the ideas you find hard", revisit: "from topics due for revision", recent: "from what you studied lately", first: "from the start of your book" };

export default function Revise() {
  const voice = useVoiceState();
  const talkAbout = useTalkAbout();
  // Server texts come in both languages: an English display shows only the English ones.
  const { d, pick } = useT();
  const showTa = d !== "en";
  // Book text that only exists in Tamil (no English line) still shows; it is the book's own text.
  const [params] = useSearchParams();
  // From the Home donut: /app/revise?bucket=needs_practice lists that bucket's topics above the quiz.
  const bucket = BUCKETS.find((b) => b.id === params.get("bucket"))?.id ?? null;
  const charts = useLoad(() => (bucket ? chartsApi.get() : Promise.resolve(null)), [bucket]);
  const bucketTopics = bucket && charts.state === "ok" && charts.data ? charts.data.buckets[bucket] ?? [] : [];
  const quiz = useLoad(() => quizApi.questions(5), [], { live: false });
  const [i, setI] = useState(0);
  const [picked, setPicked] = useState<string | null>(null);
  const [result, setResult] = useState<QuizResult | null>(null);
  const [score, setScore] = useState(0);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const qs = quiz.state === "ok" ? quiz.data.questions : [];
  const q = qs[i];
  const answer = async (choice: string) => {
    if (!q || result || busy) return;
    setBusy(true);
    setErr(null);
    setPicked(choice);
    try {
      const r = await quizApi.answer(q.id, choice);
      setResult(r);
      if (r.correct) setScore((s) => s + 1);
    } catch (e) {
      setErr(describeError(e).en);
      setPicked(null);
    } finally {
      setBusy(false);
    }
  };
  const next = () => {
    setResult(null);
    setPicked(null);
    setI((x) => x + 1);
  };

  return (
    <>
      <div className="shrink-0">
        <h1 className="text-2xl font-bold">Revise</h1>
        <p className="m-0 mt-0.5 text-sm text-ink-2">{quiz.state === "ok" && quiz.data.source ? `Quick questions ${SOURCE[quiz.data.source] ?? "from your book"}` : "Quick questions from your book"}</p>
      </div>
      {bucket && (
        <GlassCard title={`${bucketLabel(bucket, "english")} topics`} icon={RefreshCw}>
          {charts.state === "loading" ? (
            <div className="h-16 animate-pulse rounded-2xl bg-surface-mid" />
          ) : bucketTopics.length ? (
            <ul className="m-0 flex list-none flex-wrap gap-2 p-0">
              {bucketTopics.map((t) => (
                <li key={t.topic_id}>
                  <button type="button" onClick={() => talkAbout({ topic_id: t.topic_id })} className="inline-flex min-h-10 items-center gap-1.5 rounded-full border border-outline-variant bg-white px-3.5 text-[14px] font-semibold hover:bg-surface-low">
                    {t.title}
                    <ArrowRight className="size-4 text-primary" aria-hidden />
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="m-0 text-sm text-ink-2">No topics here right now.</p>
          )}
        </GlassCard>
      )}
      {quiz.state === "loading" ? (
        <div className="h-40 animate-pulse rounded-[24px] bg-surface-mid" />
      ) : quiz.state !== "ok" ? (
        <Soon>{quiz.state === "error" ? quiz.message : friendlyError("generic")}</Soon>
      ) : qs.length === 0 ? (
        <Soon>No questions right now. Talk about a topic and your quiz fills up.</Soon>
      ) : !q ? (
        <GlassCard title="Done" icon={Check}>
          <div className="flex items-center gap-3">
            <Ring value={score / qs.length} label={`${score}/${qs.length}`} />
            <p className="m-0">You got {score} of {qs.length}. Right answers turned those ideas greener; missed ones come back as revisits.</p>
          </div>
          <Button className="self-start" onClick={() => { voice.playClip?.("practice"); setI(0); setScore(0); quiz.reload(); }}><RefreshCw />More questions</Button>
        </GlassCard>
      ) : (
        <GlassCard title={`Question ${i + 1} of ${qs.length}`} icon={RefreshCw}>
          {(q.topic_title_ta || q.topic_title_en) && <p className={cn("m-0 text-xs font-semibold text-primary", d === "ta" && "ta")} data-bilingual-term={!showTa && !q.topic_title_en ? "" : undefined}>{pick(q.topic_title_en, q.topic_title_ta)}{q.page ? ` · page ${q.page}` : ""}</p>}
          {(showTa || !q.prompt_en) && q.prompt_ta && <p className="ta m-0 text-[22px] leading-relaxed" lang="ta" data-bilingual-term={showTa ? undefined : ""}>{q.prompt_ta}</p>}
          {q.prompt_en && <p className={cn("m-0", showTa ? "text-[15px] text-ink-2" : "text-[20px] leading-relaxed")}>{q.prompt_en}</p>}
          <div className="flex flex-col gap-2" role="group" aria-label="Options">
            {q.options.map((o) => {
              const isRight = result && o.id === result.correct_option;
              const isWrongPick = result && picked === o.id && !result.correct;
              return (
                <button
                  key={o.id}
                  type="button"
                  disabled={!!result || busy}
                  onClick={() => answer(o.id)}
                  aria-pressed={picked === o.id}
                  className={cn(
                    "flex min-h-12 items-start gap-2 rounded-[16px] border px-3 py-2 text-left",
                    isRight ? "border-primary bg-primary-container" : isWrongPick ? "border-amber bg-amber-container" : "border-outline-variant bg-white hover:bg-surface-low",
                  )}
                >
                  <b className="mt-0.5 text-primary">{o.id})</b>
                  <span className="min-w-0">
                    {(showTa || !o.text_en) && o.text_ta && <span className="ta block text-[17px]" lang="ta" data-bilingual-term={showTa ? undefined : ""}>{o.text_ta}</span>}
                    {o.text_en && <span className={cn("block", showTa ? "text-[14px] text-ink-2" : "text-[16px]")}>{o.text_en}</span>}
                  </span>
                </button>
              );
            })}
          </div>
          {err && <p className="m-0 text-sm text-error">{err}</p>}
          {result && (
            <div className={cn("flex flex-col gap-1 rounded-[18px] px-4 py-3", result.correct ? "bg-primary-container text-on-primary-container" : "bg-amber-container text-on-amber-container")}>
              <p className="m-0 flex items-center gap-2 font-bold">{result.correct ? <Check className="size-5" /> : <X className="size-5" />}{result.correct ? "Semma! That's right." : `Not this time. The answer is ${result.correct_option}).`}</p>
              {(showTa || !result.explanation_en) && result.explanation_ta && <p className="ta m-0 text-[17px]" lang="ta" data-bilingual-term={showTa ? undefined : ""}>{result.explanation_ta}</p>}
              {result.explanation_en && <p className="m-0 text-sm">{result.explanation_en}</p>}
              <p className="m-0 text-xs font-semibold">
                {result.page ? `See page ${result.page}` : ""}
                {result.revisit_scheduled ? `${result.page ? " · " : ""}A revisit is planned for this topic.` : ""}
              </p>
            </div>
          )}
          {result && (
            <Button className="self-start" onClick={next}>
              {i + 1 < qs.length ? "Next question" : "Finish"}
              <ArrowRight />
            </Button>
          )}
        </GlassCard>
      )}
    </>
  );
}
