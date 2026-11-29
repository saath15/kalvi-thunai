// The real lesson: story sentence by sentence, the flip, teach-back, scoring, gap questions,
// mini-stories and ladder explanations, early-class gaps, the idea map and the revisit note.
// Everything shown comes from the server's lesson.* events (src/lesson/reducer.ts).
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { motion, AnimatePresence, useReducedMotion } from "motion/react";
import { ArrowLeft, BookOpen, CalendarClock, Check, ChevronDown, GraduationCap, HeartHandshake, Leaf, Mic, Phone, RefreshCw, Sparkles, Square, X } from "lucide-react";
import { toast } from "sonner";
import { BottomSheet } from "@/components/BottomSheet";
import { EmptyState, G } from "@/components/bits";
import { IdeaMap, LeafBurst } from "@/components/IdeaMap";
import { Confetti, IdeaPlant } from "@/components/visuals";
import { Button } from "@/components/ui/button";
import { cn } from "@/components/ui/utils";
import { api, type Topic } from "@/lib/api";
import { topicIdOf, toLeaves, type TopicCard } from "@/lesson/reducer";
import { useLesson } from "@/lesson/useLesson";
import { useSession } from "@/state/session";
import { useVoiceState } from "@/state/voice";
import { OrbPanel } from "@/app/Shell";
import { useIsTablet } from "@/lib/hooks";

const STEPS: [string, string, string[]][] = [
  ["story", "Story", ["topic", "story"]],
  ["teach", "You teach", ["flip", "teach"]],
  ["check", "Check", ["score", "unsure", "praise", "gap", "prerequisite"]],
  ["map", "Idea map", ["finish"]],
];

export function PageChip({ page }: { page: number }) {
  return (
    <span className="inline-flex min-h-8 items-center gap-1.5 self-start rounded-full bg-primary-container px-3 text-[13px] font-semibold text-on-primary-container" title={`Open your textbook to page ${page}`}>
      <BookOpen className="size-4" aria-hidden />
      See page {page}
    </span>
  );
}

function TopicPick({ card, onPick }: { card: TopicCard; onPick: () => void }) {
  return (
    <button type="button" onClick={onPick} className="flex w-full items-start gap-3 rounded-[20px] border border-outline-variant bg-white p-3.5 text-left hover:shadow-soft">
      <BookOpen className="mt-1 size-5 shrink-0 text-primary" aria-hidden />
      <span className="min-w-0 flex-1">
        {card.title_ta && <span className="ta block text-[18px] font-semibold" lang="ta">{card.title_ta}</span>}
        <span className="block text-sm text-ink-2">{card.title_en}</span>
      </span>
      {card.page ? <span className="shrink-0 text-xs font-semibold text-ink-2">p{card.page}</span> : null}
    </button>
  );
}

export default function Lesson() {
  const nav = useNavigate();
  const [params] = useSearchParams();
  const topicId = params.get("topic");
  const { me } = useSession();
  const voice = useVoiceState();
  const reduce = useReducedMotion();
  const lesson = useLesson();
  const tablet = useIsTablet();
  const s = lesson.state;
  const [topic, setTopic] = useState<Topic | null>(null);
  const [mapOpen, setMapOpen] = useState(false);
  const started = useRef(false);
  const storyEnd = useRef<HTMLDivElement>(null);

  // Seed the topic card and its ideas (all grey) from the real topics index.
  useEffect(() => {
    if (!topicId) return;
    api
      .topics(me?.class)
      .then((r) => setTopic(r.topics.find((t) => t.id === topicId) ?? null))
      .catch(() => setTopic(null));
  }, [topicId, me?.class]);

  // Start once (a timer so React StrictMode's double effect in dev does not start twice).
  useEffect(() => {
    if (started.current || !lesson.available) return;
    if (topicId && topic === null) return; // wait for the card
    const t = setTimeout(() => {
      started.current = true;
      const revisit = Number(params.get("revisit"));
      void lesson.start({
        topicId: topicId ?? undefined,
        revisitId: Number.isInteger(revisit) && revisit > 0 ? revisit : undefined,
        topic: topic ? { topic_id: topic.id, title_en: topic.title_en, title_ta: topic.title_ta, class: topic.class, page: topic.page } : null,
        ideas: topic ? topic.key_ideas.map((i) => ({ id: i.id, en: i.en, ta: i.ta, page: i.page ?? topic.page, status: "missing" as const })) : [],
      });
    }, 0);
    return () => clearTimeout(t);
  }, [lesson.available, topic, topicId]); // eslint-disable-line react-hooks/exhaustive-deps

  // The idea map opens by itself at the end.
  useEffect(() => {
    if (s.finished) setMapOpen(true);
  }, [s.finished]);

  useEffect(() => {
    if (!s.notice) return;
    if (s.notice.kind === "noise") toast("Sattham jaasthi-aa irukku", { description: "It's noisy. Hold the phone near your mouth and say it again." });
    if (s.notice.kind === "nudge" && s.notice.text === "wrap_up") toast("Time is up", { description: "Let's see what you explained." });
    else if (s.notice.kind === "nudge") toast("Paravaala, onnu mattum sollu", { description: "No worries, say just one thing you remember." });
    if (s.notice.kind === "caption_fix" && s.notice.text) toast("Caption fixed", { description: s.notice.text });
    lesson.clearNotice();
  }, [s.notice]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    storyEnd.current?.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "nearest" });
  }, [s.story.length, reduce]);

  useEffect(() => {
    if (s.command?.action === "navigate" && typeof s.command.args.screen === "string" && !s.command.needs_confirmation) nav(`/app/${s.command.args.screen}`);
  }, [s.command]); // eslint-disable-line react-hooks/exhaustive-deps

  const card = s.topic ?? (topic ? { title_en: topic.title_en, title_ta: topic.title_ta, page: topic.page, class: topic.class } : null);
  const stepIdx = Math.max(0, STEPS.findIndex(([, , names]) => names.includes(s.step ?? "topic")));
  const ideaById = useMemo(() => new Map(s.ideas.map((i) => [i.id, i])), [s.ideas]);
  const gapIdea = s.gapIdea ? ideaById.get(s.gapIdea.idea_id) : null;
  const covered = s.ideas.filter((i) => i.status === "covered").length;
  const lastSentence = s.story.length ? s.story[s.story.length - 1].index : -1;
  // Every idea explained in the teach-back: confetti and a "semma!" badge.
  const allGreen = s.ideas.length > 0 && covered === s.ideas.length && (s.step === "score" || s.step === "praise" || s.step === "finish" || s.finished);
  // Step buttons: any step, any time. Speech is cut first. Story = tell it again (lesson.repeat);
  // You teach / Check jump with lesson.goto (asked of the server; it may not exist yet); Idea map
  // opens the sheet here.
  const goStep = (id: string) => {
    if (id === "map") return setMapOpen(true);
    if (voice.state === "speaking") voice.interrupt();
    if (id === "story") return lesson.repeat();
    lesson.goto(id === "teach" ? "teach" : "check");
  };
  useEffect(() => {
    if (s.error === "unknown_type") toast("That jump is not ready yet", { description: "Use the buttons below for now." });
  }, [s.error]);

  // A leaf burst on the Idea map chip whenever an idea turns green.
  const prevCovered = useRef(0);
  const [burst, setBurst] = useState(false);
  useEffect(() => {
    if (covered > prevCovered.current && prevCovered.current >= 0 && s.phase !== "starting") {
      setBurst(true);
      const t = setTimeout(() => setBurst(false), 900);
      prevCovered.current = covered;
      return () => clearTimeout(t);
    }
    prevCovered.current = covered;
  }, [covered]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!lesson.available) {
    return (
      <EmptyState icon={Mic} gradient={G.amber} title="Voice is not connected" titleTa="குரல் இணைப்பு இல்லை">
        The lesson runs over the voice connection. Please reload the page or try again in a moment.
      </EmptyState>
    );
  }

  return (
    <>
      <div className="flex shrink-0 items-start gap-2">
        <button type="button" onClick={async () => { await lesson.stop(); nav("/app/home"); }} className="-ml-2 grid size-12 shrink-0 place-items-center rounded-full hover:bg-surface-mid" aria-label="Back to topics">
          <ArrowLeft className="size-6" />
        </button>
        <div className="min-w-0 flex-1">
          {card?.title_ta ? <h1 className="ta text-[24px] font-bold leading-snug" lang="ta">{card.title_ta}</h1> : <h1 className="text-2xl font-bold">{s.step === "topic" || !card ? "Pick a topic" : "Lesson"}</h1>}
          {card?.title_en && <p className="m-0 text-sm text-ink-2">{card.title_en}</p>}
          <div className="mt-2 flex flex-wrap gap-2">
            {card?.page ? <PageChip page={card.page} /> : null}
            {s.ideas.length > 0 && (
              <button type="button" onClick={() => setMapOpen(true)} className="relative inline-flex min-h-8 items-center gap-1.5 rounded-full border border-outline-variant bg-white px-3 text-[13px] font-semibold">
                <span className="relative"><Leaf className="size-4 text-primary" aria-hidden /><LeafBurst show={burst} /></span>
                Idea map · {covered}/{s.ideas.length}
              </button>
            )}
          </div>
        </div>
      </div>

      {!tablet && <OrbPanel compact />}

      <nav aria-label="Lesson steps">
        <ol className="m-0 grid shrink-0 list-none grid-cols-4 gap-1.5 p-0">
          {STEPS.map(([id, label], k) => (
            <li key={id} className="min-w-0">
              <button
                type="button"
                onClick={() => goStep(id)}
                disabled={s.phase === "idle" || s.phase === "starting"}
                aria-current={k === stepIdx ? "step" : undefined}
                className={cn(
                  "flex min-h-11 w-full items-center justify-center gap-1 rounded-full px-1 text-[12px] font-semibold transition-colors disabled:opacity-60 sm:text-[13px]",
                  k < stepIdx || (id === "map" && s.finished) ? "bg-primary-container text-on-primary-container hover:bg-[#a6e3a0]" : k === stepIdx ? "bg-primary text-white" : "bg-surface-mid text-ink-2 hover:bg-surface-high",
                )}
              >
                {(k < stepIdx || (id === "map" && s.finished)) && <Check className="size-3.5 shrink-0" aria-label="done" />}
                <span className="truncate">{label}</span>
              </button>
            </li>
          ))}
        </ol>
      </nav>

      <Confetti show={allGreen} />
      {allGreen && (
        <section role="status" className="flex shrink-0 items-center gap-3 rounded-[24px] bg-gradient-to-br from-primary to-[#3f8a43] p-4 text-white">
          <IdeaPlant statuses={s.ideas.map((i) => i.status)} size={64} />
          <div className="min-w-0">
            <p className="m-0 text-[22px] font-bold">Semma!</p>
            <p className="ta m-0 text-[16px]" lang="ta">எல்லா கருத்துகளையும் சொல்லிட்டே! All {s.ideas.length} ideas are green.</p>
          </div>
        </section>
      )}

      {s.distress && (
        <section role="alert" className="flex shrink-0 flex-col gap-3 rounded-[24px] border-2 border-tertiary bg-white p-4">
          <div className="flex items-center gap-3">
            <span className="grid size-12 shrink-0 place-items-center rounded-2xl bg-tertiary-container text-on-tertiary-container">
              <HeartHandshake className="size-6" />
            </span>
            <div className="min-w-0">
              <p className="ta m-0 text-[20px] font-semibold" lang="ta">நீ தனியா இல்லை.</p>
              <p className="m-0 text-sm text-ink-2">You are not alone. Talk to an elder you trust, or call {s.distress.service}.</p>
            </div>
          </div>
          <a href={`tel:${s.distress.helpline}`} className="inline-flex min-h-14 items-center justify-center gap-2 rounded-[18px] bg-tertiary px-5 text-[18px] font-bold text-white">
            <Phone className="size-5" />
            {s.distress.service} {s.distress.helpline}
          </a>
          <p className="m-0 text-xs text-ink-2">Free, any time, in Tamil and English. The lesson is paused.</p>
          <Button variant="outline" onClick={lesson.resume} className="self-start">
            Continue the lesson
          </Button>
        </section>
      )}

      {s.phase === "starting" && <div className="linear-progress w-full shrink-0" role="progressbar" aria-label="Starting the lesson" />}

      {s.confirmCard && (
        <section className="flex shrink-0 flex-col gap-3 rounded-[24px] bg-primary-container p-4 text-on-primary-container">
          <p className="ta m-0 text-[22px] leading-snug" lang="ta">
            பக்கம் {s.confirmCard.page}, {s.confirmCard.title_ta}. சரியா?
          </p>
          <p className="m-0 text-sm">Page {s.confirmCard.page}, {s.confirmCard.title_en}. Sari-ya?</p>
          <div className="flex flex-wrap gap-2">
            <Button onClick={() => lesson.confirm(true)}><Check />Aama</Button>
            <Button variant="outline" onClick={() => lesson.confirm(false)}><X />Illa</Button>
          </div>
        </section>
      )}

      {!s.sttDown && s.cards.length > 0 && (
        <section className="flex shrink-0 flex-col gap-2">
          <p className="m-0 font-semibold">Did you mean one of these?</p>
          {s.cards.map((c) => (
            <TopicPick key={topicIdOf(c) ?? c.title_en} card={c} onPick={() => topicIdOf(c) && lesson.pick(topicIdOf(c)!)} />
          ))}
        </section>
      )}

      {s.gaps.map((g) => (
        <section key={`${g.idea_id}-${g.label}`} className="flex shrink-0 items-start gap-3 rounded-[24px] bg-amber-container p-4 text-on-amber-container">
          <GraduationCap className="mt-0.5 size-6 shrink-0" aria-hidden />
          <div className="min-w-0 flex-1">
            <p className="m-0 text-xs font-bold uppercase tracking-[.4px]">{g.fixed ? "Basic fixed" : "Gap found"}</p>
            <p className="m-0 text-[17px] font-semibold">{g.label}</p>
            {g.prerequisite?.title_ta && <p className="ta m-0 text-[16px]" lang="ta">{g.prerequisite.title_ta}</p>}
            {g.reason && <p className="m-0 mt-1 text-sm">{g.reason}</p>}
          </div>
          {g.fixed && <Check className="size-6 shrink-0" aria-label="fixed" />}
        </section>
      ))}

      {s.story.length > 0 && s.step !== "story" && s.step !== "topic" && !s.storyIsPrerequisite && (
        <details className="shrink-0 rounded-[20px] border border-outline-variant bg-white px-4 py-2">
          <summary className="flex min-h-10 cursor-pointer items-center gap-2 font-semibold"><Sparkles className="size-4 text-primary" aria-hidden />The story ({s.story.length} lines)</summary>
          {s.story.map((x) => <p key={x.index} className="ta m-0 mb-1 text-[17px] text-ink-2" lang="ta">{x.text}</p>)}
        </details>
      )}

      {s.story.length > 0 && (s.step === "story" || s.step === "topic" || s.storyIsPrerequisite) && (
        <section className="flex shrink-0 flex-col gap-2 rounded-[24px] border border-outline-variant bg-white p-4" aria-live="polite">
          <p className="m-0 flex items-center gap-2 text-xs font-bold uppercase tracking-[.4px] text-primary">
            <Sparkles className="size-4" aria-hidden />
            {s.storyIsPrerequisite ? "One-minute basic" : "Story"}
            {s.storyTotal ? <span className="font-semibold text-ink-2">· {Math.min(s.story.length, s.storyTotal)} of {s.storyTotal}</span> : null}
          </p>
          <div className="flex flex-col gap-2">
            <AnimatePresence initial={false}>
              {s.story.map((x) => (
                <motion.p
                  key={x.index}
                  initial={reduce ? false : { opacity: 0, y: 8 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.3 }}
                  className={cn("ta m-0 shrink-0 leading-relaxed", x.index === lastSentence && s.step === "story" ? "text-[22px] font-medium text-ink" : "text-[18px] text-ink-2")}
                  lang="ta"
                >
                  {x.text}
                </motion.p>
              ))}
            </AnimatePresence>
            <div ref={storyEnd} />
          </div>
          {(s.listen?.kind === "story_tail" || s.step === "story") && (
            <Button variant="outline" className="self-start" onClick={() => { if (voice.state === "speaking") voice.interrupt(); lesson.repeat(); }}>
              <RefreshCw />
              Tell it again
            </Button>
          )}
        </section>
      )}

      {s.sttDown && (
        <section className="flex shrink-0 flex-col gap-3 rounded-[24px] bg-amber-container p-4 text-on-amber-container">
          <p className="m-0 font-semibold">I can't hear right now. Tap a topic, or try listening again.</p>
          {s.cards.map((c) => (
            <TopicPick key={topicIdOf(c) ?? c.title_en} card={c} onPick={() => topicIdOf(c) && lesson.pick(topicIdOf(c)!)} />
          ))}
          <Button variant="outline" onClick={lesson.retry} className="self-start">
            <RefreshCw />
            Try again
          </Button>
        </section>
      )}

      {s.ideas.length > 0 && s.step !== "story" && s.step !== "topic" && (
        <ul className="m-0 flex shrink-0 list-none flex-wrap gap-1.5 p-0" aria-label="Idea leaves">
          {s.ideas.map((i) => (
            <li key={i.id} className={cn("inline-flex max-w-full items-center gap-1.5 rounded-full px-2.5 py-1 text-[12px] font-semibold", i.status === "covered" ? "bg-primary-container text-on-primary-container" : i.status === "partly" ? "bg-amber-container text-on-amber-container" : "bg-surface-mid text-ink-2")} title={i.en}>
              <Leaf className="size-3.5 shrink-0" aria-hidden />
              <span className="ta max-w-[16ch] truncate" lang="ta">{i.ta || i.en || i.id}</span>
              <span className="sr-only">{i.status}</span>
            </li>
          ))}
        </ul>
      )}
      {(s.step === "flip" || s.step === "teach") && (
        <section className="flex shrink-0 flex-col gap-1 rounded-[24px] bg-primary p-4 text-white">
          <p className="ta m-0 text-[22px] font-semibold" lang="ta">இப்போ நீ டீச்சர், நான் ஸ்டூடன்ட்.</p>
          <p className="m-0 text-sm text-[#dff5dc]">Now you are the teacher. Explain it to me in your own words. Say “mudinjiduchu” when you are done.</p>
          {s.step === "teach" && s.terms.length > 0 && (
            <ul className="m-0 mt-1 flex list-none flex-wrap gap-1.5 p-0" aria-label="Words from the book">
              {s.terms.map((t) => (
                <li key={t.en} className="rounded-full bg-white/20 px-2.5 py-1 text-[13px]">
                  <b>{t.en}</b>{t.ta ? <span className="ta" lang="ta"> · {t.ta}</span> : null}
                </li>
              ))}
            </ul>
          )}
          {s.step === "teach" && (
            <Button variant="tonal" size="lg" className="mt-2 w-full sm:w-auto sm:self-start" onClick={lesson.turnEnd}>
              <Check />
              Mudinjidhu · I'm done
            </Button>
          )}
        </section>
      )}

      {s.thinking && (
        <section className="flex shrink-0 flex-col gap-2 rounded-[24px] border border-outline-variant bg-white p-4">
          <p className="ta m-0 text-[20px]" lang="ta">ஒரு நிமிஷம், யோசிக்கிறேன்…</p>
          <div className="linear-progress w-full" role="progressbar" aria-label="Checking what you said" />
        </section>
      )}

      {s.transcript && !s.thinking && (s.step === "score" || s.step === "praise" || s.step === "gap" || s.step === "unsure") && (
        <details className="shrink-0 rounded-[20px] border border-outline-variant bg-white px-4 py-3">
          <summary className="flex min-h-10 cursor-pointer items-center gap-2 font-semibold">
            <ChevronDown className="size-4" aria-hidden />
            What you said
          </summary>
          <p className="ta m-0 mt-1 text-[18px] text-ink-2" lang="ta">{s.transcript}</p>
        </details>
      )}

      {gapIdea && s.gapIdea && (
        <section className="flex shrink-0 flex-col gap-2 rounded-[24px] border border-outline-variant bg-white p-4">
          <p className="m-0 text-xs font-bold uppercase tracking-[.4px] text-primary">Question {s.gapIdea.attempt > 0 ? `· try ${s.gapIdea.attempt}` : ""}</p>
          {gapIdea.ta && <p className="ta m-0 text-[20px]" lang="ta">{gapIdea.ta}</p>}
          {gapIdea.en && <p className="m-0 text-sm text-ink-2">{gapIdea.en}</p>}
          {s.gapIdea.told === false && <p className="m-0 text-sm text-ink-2">The story didn't tell this one. It's in your book{gapIdea.page ? ` on page ${gapIdea.page}` : ""}.</p>}
          {gapIdea.page ? <PageChip page={gapIdea.page} /> : null}
          {s.listen?.kind === "probe" && (
            <div className="flex flex-wrap gap-2">
              <Button variant="outline" onClick={lesson.repeat}>Say it again</Button>
              <Button variant="tonal" onClick={lesson.simpler}>Simpler please</Button>
              <Button variant="ghost" onClick={lesson.skip}>I don't know</Button>
            </div>
          )}
        </section>
      )}

      {s.miniStory && (
        <section className="flex shrink-0 flex-col gap-2 rounded-[24px] bg-primary-container p-4 text-on-primary-container">
          <p className="m-0 text-xs font-bold uppercase tracking-[.4px]">A small story</p>
          <p className="ta m-0 text-[20px] leading-relaxed" lang="ta">{s.miniStory.text}</p>
        </section>
      )}

      {s.explain && (s.explain.sentences.length > 0 || s.explain.steps.length > 0) && (
        <section className="flex shrink-0 flex-col gap-2 rounded-[24px] border border-outline-variant bg-white p-4">
          <p className="m-0 text-xs font-bold uppercase tracking-[.4px] text-primary">{levelLabel(s.explain.level)}</p>
          {s.explain.steps.length > 0 ? (
            <ol className="m-0 flex list-decimal flex-col gap-1.5 pl-6">
              {s.explain.steps.map((st, k) => (
                <li key={k} className="ta text-[19px]" lang="ta">{st.sentences.join(" ")}</li>
              ))}
            </ol>
          ) : (
            s.explain.sentences.map((x, k) => <p key={k} className="ta m-0 text-[20px] leading-relaxed" lang="ta">{x}</p>)
          )}
          <div className="flex flex-wrap items-center gap-2">
            {s.explain.pages.map((p) => <PageChip key={p} page={p} />)}
            {s.explain.can_simplify && (
              <Button variant="tonal" onClick={lesson.simpler}>
                Simpler please
              </Button>
            )}
          </div>
        </section>
      )}

      {s.phase === "done" && (
        <section className="flex shrink-0 flex-col gap-3 rounded-[24px] border border-outline-variant bg-white p-4">
          {s.done?.saved ? (
            <>
              <p className="m-0 flex items-center gap-2 font-semibold"><CalendarClock className="size-5 text-primary" />Revisit scheduled</p>
              <p className="ta m-0 text-[20px]" lang="ta">மூணு நாள் கழிச்சு திரும்ப கேக்குறேன்!</p>
              <p className="m-0 text-sm text-ink-2">I'll ask you again in 3 days, then in 7 and 21 days. It shows in Revise.</p>
            </>
          ) : (
            <p className="m-0 text-ink-2">{s.done?.stopped ? "The lesson stopped." : "The lesson ended."}</p>
          )}
          <div className="flex flex-wrap gap-2">
            {s.ideas.length > 0 && <Button variant="tonal" onClick={() => setMapOpen(true)}><Leaf />Idea map</Button>}
            <Button onClick={() => nav("/app/home")}><BookOpen />More topics</Button>
          </div>
        </section>
      )}

      {s.phase === "error" && (
        <EmptyState icon={RefreshCw} gradient={G.amber} title="The lesson stopped" action={<Button variant="outline" onClick={() => nav("/app/home")}>Back to topics</Button>}>
          {s.error}
        </EmptyState>
      )}

      {s.phase !== "done" && s.phase !== "error" && (
        <Button variant="outline" className="shrink-0 self-start" onClick={async () => { await lesson.stop(); }}>
          <Square className="size-4" fill="currentColor" />
          Stop lesson
        </Button>
      )}

      {voice.keyNotSet && s.phase !== "idle" && (
        <p className="m-0 shrink-0 text-sm text-ink-2">Live listening needs a speech key on the server. Stories with saved audio still play.</p>
      )}

      <BottomSheet open={mapOpen} onOpenChange={setMapOpen} title="Idea map" description={card?.title_en ? `${card.title_en}${card.page ? ` · page ${card.page}` : ""}` : undefined}>
        <div className="flex flex-col gap-3">
          {s.ideas.length > 0 && <div className="flex justify-center"><IdeaPlant statuses={s.ideas.map((i) => i.status)} /></div>}
          {s.ideas.length ? <IdeaMap ideas={toLeaves(s.ideas)} /> : <p className="m-0 text-ink-2">The ideas show here once a topic is picked.</p>}
          {s.finished && s.done?.saved && <p className="ta m-0 text-[18px] text-primary" lang="ta">மூணு நாள் கழிச்சு திரும்ப கேக்குறேன்!</p>}
        </div>
      </BottomSheet>
    </>
  );
}

export function levelLabel(level?: number | null): string {
  return ({ 1: "Simple", 2: "Simpler", 3: "Simplest", 4: "Basics" } as Record<number, string>)[level ?? 1] ?? "Simple";
}
