// The structured answer card. Renders the card JSON as React text nodes only: no HTML strings,
// no raw-HTML injection of any kind. Links out only for http(s) sources, with rel="noopener noreferrer".
import { useState } from "react";
import { BookOpen, ExternalLink, Lightbulb, Pin, CircleHelp } from "lucide-react";
import { BottomSheet } from "@/components/BottomSheet";
import { cn } from "@/components/ui/utils";
import { LEVEL_LABEL, type AnswerCard as Card } from "@/lib/card";

/** English terms inside Tamil text get a green highlight (Latin-script words). */
function Highlight({ text, terms }: { text: string; terms: string[] }) {
  if (!terms.length) return <>{text}</>;
  const sorted = [...terms].sort((a, b) => b.length - a.length).map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const re = new RegExp(`(${sorted.join("|")})`, "gi");
  const parts = text.split(re);
  return (
    <>
      {parts.map((p, i) =>
        i % 2 === 1 ? (
          <mark key={i} className="rounded-md bg-primary-container px-1 font-semibold text-on-primary-container">
            {p}
          </mark>
        ) : (
          <span key={i}>{p}</span>
        ),
      )}
    </>
  );
}

export function AnswerCardView({ card, revealed, className }: { card: Card; revealed?: number; className?: string }) {
  const [big, setBig] = useState<{ url: string; page?: number | null; caption?: string | null } | null>(null);
  const terms = card.key_terms.map((k) => k.en);
  // Reveal in speaking order: short answer, steps, example, remember line, check question.
  const show = (k: number) => revealed === undefined || k < revealed;
  let k = 0;
  const idxShort = k++;
  const idxSteps = card.steps.map(() => k++);
  const idxExample = card.example ? k++ : -1;
  const idxRemember = card.remember_line ? k++ : -1;
  const idxCheck = card.check_question ? k++ : -1;
  return (
    <article className={cn("flex min-w-0 flex-col gap-3 rounded-[24px] border border-outline-variant bg-white p-4", className)} aria-label={card.title}>
      <div className="flex flex-wrap items-start gap-2">
        {/* The title is the book topic's own title (a bilingual term when it is in Tamil script). */}
        <h3 className="min-w-0 flex-1 text-[18px] font-bold" data-bilingual-term={/[\u0B80-\u0BFF]/.test(card.title) ? "" : undefined}>{card.title}</h3>
        <span className="shrink-0 rounded-full bg-secondary px-2.5 py-1 text-xs font-semibold text-on-secondary-container">{LEVEL_LABEL[card.level]}</span>
      </div>
      {show(idxShort) && (
        <p className="ta m-0 text-[22px] leading-relaxed" lang="ta">
          <Highlight text={card.short_answer} terms={terms} />
        </p>
      )}
      {card.steps.length > 0 && (
        <ol className="m-0 flex list-none flex-col gap-2 p-0">
          {card.steps.map((st, i) =>
            show(idxSteps[i]) ? (
              <li key={i} className="flex gap-3">
                <span className="grid size-8 shrink-0 place-items-center rounded-full bg-primary text-sm font-bold text-white">{i + 1}</span>
                <span className="ta min-w-0 flex-1 text-[20px] leading-relaxed" lang="ta">
                  <Highlight text={st} terms={terms} />
                </span>
              </li>
            ) : null,
          )}
        </ol>
      )}
      {card.example && show(idxExample) && (
        <section className="rounded-[20px] bg-tertiary-container px-4 py-3 text-on-tertiary-container">
          <p className="m-0 flex items-center gap-1.5 text-xs font-bold uppercase tracking-[.4px]">
            <Lightbulb className="size-4" aria-hidden />
            Example
          </p>
          <p className="ta m-0 mt-1 text-[19px] leading-relaxed" lang="ta">
            {card.example}
          </p>
        </section>
      )}
      {card.figures && card.figures.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {card.figures.map((f, i) => (
            <button key={i} type="button" onClick={() => setBig(f)} className="min-w-0 max-w-[220px] overflow-hidden rounded-[16px] border border-outline-variant bg-white text-left" aria-label="Enlarge the figure">
              <img src={f.url} alt={f.caption || `Figure from your book${f.page ? `, page ${f.page}` : ""}`} loading="lazy" className="block h-32 w-full object-contain" />
              <span className="block px-2 py-1 text-[12px] text-ink-2">{f.caption || "Figure from your book"}{f.page ? `, page ${f.page}` : ""}</span>
            </button>
          ))}
        </div>
      )}
      {card.key_terms.length > 0 && (
        <ul className="m-0 flex list-none flex-wrap gap-2 p-0" aria-label="Key terms">
          {card.key_terms.map((t, i) => (
            <li key={i} className="flex min-w-0 max-w-full flex-wrap items-center gap-1.5 rounded-2xl border border-outline-variant px-2 py-1.5">
              <span className="rounded-full bg-primary px-2.5 py-0.5 text-[13px] font-semibold text-white">{t.en}</span>
              {t.ta && <span className="ta min-w-0 text-[16px]" lang="ta" data-bilingual-term="">{t.ta}</span>}
            </li>
          ))}
        </ul>
      )}
      {card.remember_line && show(idxRemember) && (
        <p className="m-0 flex items-start gap-2 rounded-[18px] bg-primary-container px-3 py-2.5 text-on-primary-container">
          <Pin className="mt-1 size-4 shrink-0" aria-hidden />
          <span className="ta text-[19px] font-semibold" lang="ta">
            {card.remember_line}
          </span>
        </p>
      )}
      {card.check_question && show(idxCheck) && (
        <p className="m-0 flex items-start gap-2 text-ink">
          <CircleHelp className="mt-1 size-5 shrink-0 text-primary" aria-hidden />
          <span className="ta text-[19px]" lang="ta">
            {card.check_question}
          </span>
        </p>
      )}
      {card.sources.length > 0 && (
        <ul className="m-0 flex list-none flex-wrap gap-2 p-0" aria-label="Sources">
          {card.sources.map((s, i) =>
            s.kind === "book" ? (
              <li key={i} className="inline-flex min-h-8 items-center gap-1.5 rounded-full bg-primary-container px-3 text-[13px] font-semibold text-on-primary-container">
                <BookOpen className="size-4" aria-hidden />
                See page {s.page}
              </li>
            ) : (
              <li key={i} className="min-w-0 max-w-full">
                <a href={s.url} target="_blank" rel="noopener noreferrer" className="inline-flex min-h-8 max-w-full items-center gap-1.5 rounded-full border border-outline px-3 text-[13px] font-semibold text-ink">
                  <ExternalLink className="size-4 shrink-0" aria-hidden />
                  <span className="truncate">{s.title}</span>
                  <span className="shrink-0 text-ink-2">· {s.host}</span>
                </a>
              </li>
            ),
          )}
        </ul>
      )}
      {card.fallback && <p className="m-0 text-xs text-ink-2">Shown as plain text: the full card could not be read.</p>}
      <BottomSheet open={!!big} onOpenChange={(o) => !o && setBig(null)} title={big?.caption || "Figure from your book"} description={big?.page ? `Page ${big.page}` : undefined}>
        {big && <img src={big.url} alt={big.caption || "Figure from your book"} className="mx-auto block max-h-[70dvh] w-full object-contain" />}
      </BottomSheet>
    </article>
  );
}
