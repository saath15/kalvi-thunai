// Evaluation prototype UI (only when the server runs with KT_EVALUATION=1): the first-visit 18+
// gate, the footer banner, and the /about page. The server refuses sign-up, spoken sign-up and
// the voice socket without the 18+ confirmation, so this screen is a courtesy, not the guard.
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { ShieldCheck } from "lucide-react";
import { Brand } from "@/components/bits";
import { Button } from "@/components/ui/button";
import { describeError } from "@/lib/api";
import { evaluationApi, useEvaluation } from "@/lib/evaluation";

const GATE = "Kalvi Thunai prototype for the India Runs on Voice hackathon. For evaluators and adults only (18+). Not for use by children yet.";
const BANNER = "Prototype for adult evaluation. A production version for children would use a child-safe voice provider with verified parent consent.";

export function EvaluationGate({ children }: { children: ReactNode }) {
  const status = useEvaluation();
  const [ticked, setTicked] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (status === null) return null; // a moment while the server answers
  if (!status.enabled) return <>{children}</>;
  if (!status.adult_confirmed) {
    const submit = async () => {
      if (!ticked) return;
      setBusy(true);
      setError(null);
      try {
        await evaluationApi.confirmAdult();
      } catch (err) {
        setError(describeError(err).en);
      } finally {
        setBusy(false);
      }
    };
    return (
      <div className="min-h-dvh bg-surface">
        <div className="gutter mx-auto flex min-h-dvh max-w-[560px] flex-col items-center justify-center gap-6 py-12 text-center">
          <Brand />
          <ShieldCheck className="size-12 text-primary" aria-hidden />
          <h1 className="text-[26px] font-bold">For adult evaluators</h1>
          <p className="m-0 text-lg">{status.gate ?? GATE}</p>
          <label className="flex items-center gap-3 rounded-2xl border border-outline-variant bg-white px-4 py-3 text-left">
            <input type="checkbox" className="size-6" checked={ticked} onChange={(e) => setTicked(e.target.checked)} required />
            <span className="text-[17px] font-semibold">I am 18 or older</span>
          </label>
          {error && (
            <p role="alert" className="m-0 rounded-2xl bg-error-container px-4 py-3 text-on-error-container">
              {error}
            </p>
          )}
          <Button size="lg" disabled={!ticked || busy} onClick={submit} className="w-full">
            Continue
          </Button>
          <Link to="/about" className="text-sm text-primary underline">
            About this prototype
          </Link>
        </div>
      </div>
    );
  }
  return (
    // eval-on: on laptops the one-line banner's 2rem comes off every full-height screen below it,
    // so a page that fits the screen still fits with the banner (index.css).
    <div className="eval-on">
      <EvaluationBanner text={status.banner ?? BANNER} />
      {children}
    </div>
  );
}

function EvaluationBanner({ text }: { text: string }) {
  return (
    // In the page flow at the top (not fixed), so it never covers a button or the bottom bar.
    <div role="note" className="border-b border-outline-variant bg-[#f1f8ec] px-4 py-1.5 text-center text-[12px] text-ink-2 lg:box-border lg:h-8 lg:overflow-hidden lg:whitespace-nowrap lg:py-0 lg:leading-8">
      {text}{" "}
      <Link to="/about" className="text-primary underline">
        About
      </Link>
    </div>
  );
}

export function About() {
  return (
    <div className="min-h-dvh bg-surface">
      <div className="gutter mx-auto flex max-w-[720px] flex-col gap-4 py-12">
        <Brand />
        <h1 className="text-[28px] font-bold">About this prototype</h1>
        <p className="m-0 text-lg">{GATE}</p>
        <p className="m-0 text-lg">{BANNER}</p>
        <p className="m-0 text-ink-2">
          The demo family (Kavya, Class 9, and Arun, Class 6) is fictional. Their progress is sample data, made up to show the screens; the
          topic titles and pages come from the Tamil Nadu state board books. Profiles you create here are test profiles for evaluation.
        </p>
        <p className="m-0 text-ink-2">The only thing stored about the 18+ check is that it was confirmed, and when. No birth date is asked for or kept.</p>
        <Link to="/profiles" className="text-primary underline">
          Back
        </Link>
      </div>
    </div>
  );
}
