import { useEffect, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { motion } from "motion/react";
import { ThunaiFace } from "@/components/visuals";
import { Particles } from "@/components/bits";
import { store } from "@/lib/hooks";
import { LanguageSwitch } from "@/components/LanguageSwitch";
import { cn } from "@/components/ui/utils";
import { useT } from "@/i18n";
import { useSession } from "@/state/session";

export const INTRO_SEEN_KEY = "kt.introSeen";

/** The splash shows at least this long on every launch (cold load or reload), then the app. */
export const SPLASH_MIN_MS = 1300;
let launched = false; // true once this page load has shown its splash; in-app navigation never repeats it

/** Resets the once-per-load flag (tests). */
export function resetLaunch() {
  launched = false;
}

/**
 * Shows the splash at least SPLASH_MIN_MS and until the session is known, once per page load. The wait
 * is also the warm-up: the session loads, and the rest of the app fetches what it needs behind it.
 */
export function LaunchGate({ loading, children, minMs = SPLASH_MIN_MS }: { loading: boolean; children: ReactNode; minMs?: number }) {
  const [minDone, setMinDone] = useState(launched);
  const [ready, setReady] = useState(launched);
  useEffect(() => {
    if (launched) return;
    const t = setTimeout(() => setMinDone(true), minMs);
    return () => clearTimeout(t);
  }, [minMs]);
  useEffect(() => {
    if (!launched && minDone && !loading) {
      launched = true;
      setReady(true);
    }
  }, [minDone, loading]);
  return ready ? <>{children}</> : <SplashView />;
}

export function SplashView() {
  const { t, lang, taClass } = useT();
  return (
    <div role="status" aria-label="Kalvi Thunai is starting" className="relative flex min-h-dvh flex-col items-center justify-center gap-4 overflow-hidden bg-[radial-gradient(circle_at_50%_38%,#e9fbe6_0%,#ffffff_60%)] px-4 text-center">
      <Particles />
      <motion.div initial={{ scale: 0.85, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={{ duration: 0.6, ease: [0.2, 0, 0, 1] }}>
        <ThunaiFace state="idle" size={150} />
      </motion.div>
      <motion.h1 className="text-[34px] font-bold tracking-[.2px]" initial={{ y: 10, opacity: 0 }} animate={{ y: 0, opacity: 1 }} transition={{ delay: 0.15, duration: 0.5 }}>
        Kalvi Thunai
      </motion.h1>
      {lang === "ta" && <p className="ta m-0 text-lg font-semibold text-primary" lang="ta">{t("brand.sub")}</p>}
      <p className={cn("m-0 text-ink-2", taClass)} lang={lang}>{t("splash.tag")}</p>
      <LanguageSwitch className="mt-2" />
    </div>
  );
}

/** The launch splash has already played: go straight to the intro (first launch), the app or the picker. */
export default function Splash() {
  const nav = useNavigate();
  const { me, loading } = useSession();
  useEffect(() => {
    if (loading) return;
    const t = setTimeout(() => {
      if (!store.get(INTRO_SEEN_KEY)) nav("/intro", { replace: true });
      else if (me) nav("/app/home", { replace: true });
      else nav("/profiles", { replace: true });
    }, 0);
    return () => clearTimeout(t);
  }, [loading, me, nav]);
  return <SplashView />;
}
