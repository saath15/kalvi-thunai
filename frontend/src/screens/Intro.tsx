// Intro slideshow: 4 slides, scroll-snap, dots, Skip, auto-advance every 5 s, Start on the last.
// Each slide is narrated in Tamil when the voice client is present; captions always show.
import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowRight, BookOpen, Presentation, Puzzle, Users, type LucideIcon } from "lucide-react";
import { Brand, G } from "@/components/bits";
import { Button } from "@/components/ui/button";
import { cn } from "@/components/ui/utils";
import { store } from "@/lib/hooks";
import { useVoiceState } from "@/state/voice";
import { INTRO_SEEN_KEY } from "./Splash";

export interface Slide {
  id: string;
  tanglish: string;
  ta: string;
  en: string;
  captionTa: string;
  captionEn: string;
  icon: LucideIcon;
  gradient: string;
  /** Phrase id in data/phrases.json for the Tamil narration. Unset until the clip exists. */
  phrase?: string;
}

export const SLIDES: Slide[] = [
  {
    id: "story",
    tanglish: "Story-la puriyum",
    ta: "கதையா புரியும்",
    en: "Lessons become stories",
    captionTa: "இன்னைக்கு கிளாஸ் புரியலையா? உன் புத்தகப் பக்கத்தையே ஒரு சின்ன தமிழ் கதையா கேளு.",
    captionEn: "Didn't get today's class? Hear your own textbook page as a short Tamil story.",
    icon: BookOpen,
    gradient: G.g1,
  },
  {
    id: "teach",
    tanglish: "Ippo nee teacher",
    ta: "இப்போ நீ டீச்சர்",
    en: "Now you are the teacher",
    captionTa: "கேட்ட பாடத்தை உன் வார்த்தையில் திருப்பி சொல்லு. தமிழ், ஆங்கிலம், ரெண்டும் கலந்தும் சொல்லலாம்.",
    captionEn: "Explain it back in your own words: Tamil, English or a mix.",
    icon: Presentation,
    gradient: G.g2,
  },
  {
    id: "gap",
    tanglish: "Gap-a kandupidikkum",
    ta: "விட்டதைக் கண்டுபிடிக்கும்",
    en: "Finds the missed basic",
    captionTa: "முந்தைய வகுப்பில் விட்டுப்போன அடிப்படையைக் கண்டுபிடித்து, ஒரு நிமிடத்தில் சரி செய்யும்.",
    captionEn: "Spots the basic from an earlier class that you missed, and fixes it in a minute.",
    icon: Puzzle,
    gradient: G.g3,
  },
  {
    id: "family",
    tanglish: "Unga family-ku",
    ta: "உங்க குடும்பத்துக்கு",
    en: "One app for the family",
    captionTa: "ஒரே ஆப். ஒவ்வொரு பிள்ளைக்கும் தனி ப்ரொஃபைல், தனி வகுப்பு.",
    captionEn: "One app. Each child gets their own profile and class.",
    icon: Users,
    gradient: G.g4,
  },
];

export const AUTO_ADVANCE_MS = 5000;

export default function Intro() {
  const nav = useNavigate();
  const voice = useVoiceState();
  const track = useRef<HTMLDivElement>(null);
  const [i, setI] = useState(0);
  const [paused, setPaused] = useState(false);
  const last = i === SLIDES.length - 1;

  const finish = useCallback(() => {
    store.set(INTRO_SEEN_KEY, "1");
    voice.stop();
    nav("/profiles", { replace: true });
  }, [nav, voice]);

  const goTo = useCallback((k: number) => {
    const el = track.current;
    if (!el) return;
    el.scrollTo({ left: k * el.clientWidth, behavior: "smooth" });
  }, []);

  // Narration hook: speaks the slide's Tamil line when a voice client is plugged in.
  useEffect(() => {
    const phrase = SLIDES[i].phrase;
    if (phrase && voice.ready) voice.say?.(phrase);
  }, [i]);

  useEffect(() => {
    if (paused || last) return;
    const t = setTimeout(() => goTo(i + 1), AUTO_ADVANCE_MS);
    return () => clearTimeout(t);
  }, [i, paused, last, goTo]);

  const onScroll = () => {
    const el = track.current;
    if (!el || !el.clientWidth) return;
    const k = Math.round(el.scrollLeft / el.clientWidth);
    if (k !== i) setI(Math.max(0, Math.min(SLIDES.length - 1, k)));
  };

  return (
    <div className="min-h-dvh bg-surface">
      <div className="gutter mx-auto flex min-h-dvh max-w-[560px] flex-col pb-7 pt-5">
        <div className="flex shrink-0 items-center justify-between">
          <Brand />
          <Button variant="ghost" onClick={finish}>
            Skip
          </Button>
        </div>
        <div
          ref={track}
          onScroll={onScroll}
          onPointerDown={() => setPaused(true)}
          onTouchStart={() => setPaused(true)}
          className="no-scrollbar my-3 flex flex-1 snap-x snap-mandatory overflow-x-auto overscroll-x-contain"
          aria-roledescription="carousel"
          aria-label="What Kalvi Thunai does"
        >
          {SLIDES.map((s, k) => (
            <section
              key={s.id}
              className="box-border flex min-w-0 shrink-0 grow-0 basis-full snap-center flex-col items-center justify-center gap-3.5 px-1 py-2 text-center"
              aria-roledescription="slide"
              aria-label={`${k + 1} of ${SLIDES.length}`}
              aria-hidden={k !== i}
            >
              <div className="relative grid aspect-square w-[min(240px,60vw)] max-w-full place-items-center overflow-hidden rounded-[36px] shadow-soft" style={{ background: s.gradient }}>
                <s.icon className="size-[88px] text-white" strokeWidth={1.8} aria-hidden />
                <span className="absolute inset-x-[-30%] bottom-[-45%] h-[70%] rounded-full bg-white/20" aria-hidden />
              </div>
              <p className="ta m-0 text-lg font-semibold text-primary" lang="ta">
                {s.ta}
              </p>
              <h2 className="text-[26px] font-bold">{s.tanglish}</h2>
              <p className="m-0 text-[15px] font-medium text-ink-2">{s.en}</p>
              <div className="w-full max-w-[44ch] rounded-[20px] border border-outline-variant bg-white px-4 py-3 text-left">
                <p className="ta m-0 text-[20px] leading-relaxed" lang="ta">
                  {s.captionTa}
                </p>
                <p className="m-0 mt-1 text-sm text-ink-2">{s.captionEn}</p>
              </div>
            </section>
          ))}
        </div>
        <div className="mb-4 flex shrink-0 justify-center gap-1" role="tablist" aria-label="Slides">
          {SLIDES.map((s, k) => (
            <button key={s.id} type="button" role="tab" aria-selected={k === i} aria-label={`Slide ${k + 1}`} onClick={() => { setPaused(true); goTo(k); }} className="grid h-12 min-w-6 place-items-center px-1">
              <span className={cn("block h-2 rounded-full transition-all duration-300 ease-m3", k === i ? "w-[26px] bg-primary" : "w-2 bg-outline-variant")} />
            </button>
          ))}
        </div>
        <Button size="lg" className="w-full shrink-0" onClick={() => (last ? finish() : (setPaused(true), goTo(i + 1)))}>
          {last ? "Start" : "Next"}
          <ArrowRight />
        </Button>
      </div>
    </div>
  );
}
