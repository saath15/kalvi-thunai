// App shell. Phone: top bar + floating glass bottom bar with a raised centre mic.
// Tablet (768+): left navigation rail with the mic on top. Laptop (1200+): persistent sidebar.
import { useEffect, useState } from "react";
import { NavLink, useLocation, useNavigate, useOutlet } from "react-router-dom";
import * as Dialog from "@radix-ui/react-dialog";
import { motion, AnimatePresence, useReducedMotion } from "motion/react";
import { Hand, LogOut, Menu, Mic, MicOff, Square, Users } from "lucide-react";
import { toast } from "sonner";
import { AvatarTile, HintChip, KeyBanner } from "@/components/bits";
import { CaptionDots, LevelWave, Orb, ORB_LABEL } from "@/components/Orb";
import { useT } from "@/i18n";
import { friendlyError, SILENT_CODES } from "@/lib/errors";
import { ThunaiFace } from "@/components/visuals";
import { cn } from "@/components/ui/utils";
import { useIsLaptop } from "@/lib/hooks";
import { useSession } from "@/state/session";
import { useVoiceState } from "@/state/voice";
import { HAS_REAL_VOICE } from "@/state/VoiceRoot";
import { ALL_DESTS, destForPath, MAIN_DESTS } from "./nav";
import { api } from "@/lib/api";
import { ChatProvider } from "@/chat/ChatProvider";
import { dataChanged } from "@/lib/dataBus";
import { ScreenReporter } from "@/state/screen";
import type { Suggestion } from "@/chat/ChatPanel";

function useMicAction() {
  const v = useVoiceState();
  const nav = useNavigate();
  const { pathname } = useLocation();
  const laptop = useIsLaptop();
  return () => {
    // The conversation lives in the thread: phone and tablet open it, the laptop always shows it.
    if (!laptop && !pathname.startsWith("/app/talk")) nav("/app/talk");
    if (v.keyNotSet && v.ready) {
      toast("Key not set", { description: "Voice needs a provider key on the server. Demo mode can replay recorded audio." });
    }
    if (!v.ready) return v.start(); // placeholder: cycles states for UI preview
    if (v.state === "idle") v.start();
    else if (v.state === "speaking") v.interrupt();
    else v.stop();
  };
}

function MicFab({ className }: { className?: string }) {
  const v = useVoiceState();
  const onMic = useMicAction();
  const active = v.state !== "idle";
  return (
    <motion.button
      type="button"
      onClick={onMic}
      whileTap={{ scale: 0.94 }}
      aria-label={active ? "Stop" : "Talk"}
      aria-pressed={active}
      className={cn(
        "grid shrink-0 place-items-center rounded-full text-white shadow-[0_10px_24px_rgba(46,125,50,.45)]",
        active ? "bg-[radial-gradient(circle_at_35%_30%,#4caf50,#0f4a17_75%)]" : "bg-[radial-gradient(circle_at_35%_30%,#7fd27b,#2e7d32_70%)]",
        className,
      )}
    >
      {active ? <Square className="size-7" fill="currentColor" /> : <Mic className="size-8" />}
    </motion.button>
  );
}

function BottomBar() {
  const { t } = useT();
  const { pathname } = useLocation();
  const reduce = useReducedMotion();
  const left = MAIN_DESTS.slice(0, 2);
  const right = MAIN_DESTS.slice(2);
  const item = (d: (typeof MAIN_DESTS)[number]) => {
    const on = pathname.startsWith(d.path);
    return (
      <NavLink key={d.id} to={d.path} className={cn("flex h-full min-w-0 flex-col items-center justify-center gap-0.5 text-[11.5px] font-semibold", on ? "text-primary" : "text-ink-2")} aria-current={on ? "page" : undefined}>
        <span className="relative grid h-[30px] w-[52px] place-items-center">
          {on && <motion.span layoutId="bb-pill" className="absolute inset-0 rounded-[15px] bg-primary-container" transition={reduce ? { duration: 0 } : { type: "spring", duration: 0.5, bounce: 0.25 }} />}
          <d.icon className="relative size-[22px]" strokeWidth={on ? 2.5 : 2} />
          {on && <motion.span initial={{ scale: 0 }} animate={{ scale: 1 }} className="absolute -top-0.5 right-2 size-1.5 rounded-full bg-primary" />}
        </span>
        <span className="max-w-full truncate">{t(d.labelKey)}</span>
      </NavLink>
    );
  };
  return (
    <nav
      aria-label="Main"
      data-dock
      className="fixed bottom-[calc(14px+env(safe-area-inset-bottom,0px))] left-1/2 z-30 grid h-[var(--bar-h)] w-[min(440px,calc(100%-24px))] -translate-x-1/2 grid-cols-[1fr_1fr_88px_1fr_1fr] items-center rounded-[30px] border border-[rgba(194,201,189,.7)] bg-white/85 shadow-lift backdrop-blur-xl md:hidden"
    >
      {left.map(item)}
      <MicFab className="-mt-[38px] size-[76px] justify-self-center border-[5px] border-surface" />
      {right.map(item)}
    </nav>
  );
}

function NavRail() {
  const { t, lang } = useT();
  const { pathname } = useLocation();
  const reduce = useReducedMotion();
  return (
    <nav aria-label="Main" className="no-scrollbar fixed inset-y-0 left-0 z-20 hidden w-24 flex-col items-center gap-0.5 overflow-y-auto border-r border-outline-variant bg-surface-low pb-3 pt-[calc(12px+env(safe-area-inset-top,0px))] md:flex">
      <MicFab className="mb-2 mt-1 size-14 shrink-0" />
      {ALL_DESTS.filter((d) => !["help", "exercises", "revise"].includes(d.id)).map((d) => {
        const on = pathname.startsWith(d.path);
        return (
          <NavLink key={d.id} to={d.path} className={cn("flex min-h-[58px] w-20 shrink-0 flex-col items-center justify-center gap-0.5 text-center text-[11px] font-semibold leading-tight", on ? "text-primary" : "text-ink-2")} aria-current={on ? "page" : undefined}>
            <span className="relative grid h-8 w-14 place-items-center">
              {on && <motion.span layoutId="rail-pill" className="absolute inset-0 rounded-2xl bg-primary-container" transition={reduce ? { duration: 0 } : { type: "spring", duration: 0.5, bounce: 0.25 }} />}
              <d.icon className="relative size-[22px]" strokeWidth={on ? 2.5 : 2} />
            </span>
            {/* long words (Malayalam, Telugu) wrap inside the rail instead of being cut off */}
            <span className="w-full break-words px-0.5 [&:lang(ml)]:text-[10px]" lang={lang}>{t(d.labelKey)}</span>
          </NavLink>
        );
      })}
    </nav>
  );
}

function ProfileHeader() {
  const { me } = useSession();
  const { t } = useT();
  if (!me) return null;
  return (
    <div className="mb-2 flex items-center gap-3 border-b border-outline-variant px-3 pb-4 pt-2">
      <AvatarTile avatar={me.avatar} name={me.display_name} size={48} radius={16} />
      <div className="min-w-0">
        <b className="block truncate text-[17px]">{me.display_name}</b>
        <span className="block truncate text-[13px] text-ink-2">
          {t("common.class", { n: me.class })}
          {me.school ? ` · ${me.school}` : ""}
        </span>
      </div>
    </div>
  );
}

function NavList({ onPick }: { onPick?: () => void }) {
  const { t } = useT();
  const { pathname } = useLocation();
  const nav = useNavigate();
  const { logout } = useSession();
  const voice = useVoiceState();
  const row = "flex min-h-[52px] w-full items-center gap-3.5 rounded-full px-4 text-left text-[15px] font-medium text-ink hover:bg-surface-mid";
  const reportsIdx = ALL_DESTS.findIndex((d) => d.id === "reports");
  return (
    <div className="flex flex-col">
      <ProfileHeader />
      {ALL_DESTS.slice(0, reportsIdx + 1).map((d) => {
        const on = pathname.startsWith(d.path);
        return (
          <NavLink key={d.id} to={d.path} onClick={onPick} className={cn(row, on && "bg-secondary font-bold")} aria-current={on ? "page" : undefined}>
            <d.icon className="size-[22px] shrink-0" />
            {t(d.labelKey)}
          </NavLink>
        );
      })}
      <div className="mx-3 my-2 h-px bg-outline-variant" />
      <button type="button" className={row} onClick={() => { voice.stop(); onPick?.(); nav("/profiles"); }}>
        <Users className="size-[22px] shrink-0" />
        {t("nav.switch")}
      </button>
      {ALL_DESTS.slice(reportsIdx + 1).map((d) => {
        const on = pathname.startsWith(d.path);
        return (
          <NavLink key={d.id} to={d.path} onClick={onPick} className={cn(row, on && "bg-secondary font-bold")} aria-current={on ? "page" : undefined}>
            <d.icon className="size-[22px] shrink-0" />
            {t(d.labelKey)}
          </NavLink>
        );
      })}
      <button
        type="button"
        className={row}
        onClick={async () => {
          voice.stop();
          onPick?.();
          await logout();
          nav("/profiles");
        }}
      >
        <LogOut className="size-[22px] shrink-0" />
        {t("nav.logout")}
      </button>
    </div>
  );
}

function Drawer({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const reduce = useReducedMotion();
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <AnimatePresence>
        {open && (
          <Dialog.Portal forceMount>
            <Dialog.Overlay asChild forceMount>
              <motion.div className="fixed inset-0 z-40 bg-[rgba(24,29,23,.36)]" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.25 }} />
            </Dialog.Overlay>
            <Dialog.Content asChild forceMount aria-describedby={undefined}>
              <motion.aside
                className="fixed inset-y-0 left-0 z-50 flex w-[min(320px,86vw)] flex-col overflow-y-auto overscroll-contain rounded-r-[28px] bg-white px-3 pb-[calc(16px+env(safe-area-inset-bottom,0px))] pt-[calc(20px+env(safe-area-inset-top,0px))] shadow-lift outline-none"
                initial={reduce ? { opacity: 0 } : { x: "-102%" }}
                animate={reduce ? { opacity: 1 } : { x: 0 }}
                exit={reduce ? { opacity: 0 } : { x: "-102%" }}
                transition={{ duration: 0.32, ease: [0.2, 0, 0, 1] }}
              >
                <Dialog.Title className="sr-only">Menu</Dialog.Title>
                <NavList onPick={() => onOpenChange(false)} />
              </motion.aside>
            </Dialog.Content>
          </Dialog.Portal>
        )}
      </AnimatePresence>
    </Dialog.Root>
  );
}

function TopBar({ onMenu }: { onMenu: () => void }) {
  const { t, lang, taClass } = useT();
  const { me } = useSession();
  const nav = useNavigate();
  const { pathname } = useLocation();
  return (
    <header className="sticky top-0 z-20 border-b border-[rgba(194,201,189,.5)] bg-[rgba(247,251,242,.88)] pt-[env(safe-area-inset-top,0px)] backdrop-blur-md md:ml-24">
      <div className="gutter flex h-16 items-center gap-2">
        <button type="button" onClick={onMenu} className="-ml-2 grid size-12 shrink-0 place-items-center rounded-full hover:bg-surface-mid" aria-label="Open menu">
          <Menu className="size-6" />
        </button>
        <div className="flex min-w-0 flex-1 flex-col">
          <b className="truncate text-lg leading-tight">{pathname.startsWith("/app/talk") ? me?.assistant_name || "Thunai" : "Kalvi Thunai"}</b>
          <span className={cn("truncate text-xs text-ink-2", taClass)} lang={lang}>{t("brand.sub")}</span>
        </div>
        {me && (
          <button type="button" onClick={() => nav("/profiles")} aria-label="Switch student" className="shrink-0 rounded-[14px]">
            <AvatarTile avatar={me.avatar} name={me.display_name} size={40} radius={14} />
          </button>
        )}
      </div>
    </header>
  );
}

/** The orb, live caption, interrupt button and the hint chip of what can be said. */
export function OrbPanel({ compact = false, fill = false }: { compact?: boolean; fill?: boolean }) {
  const { t } = useT();
  const v = useVoiceState();
  const { me } = useSession();
  const { pathname } = useLocation();
  const dest = destForPath(pathname);
  const hearing = !!v.hearing;
  const label = t(hearing ? "orb.hearing" : ORB_LABEL[v.state]);
  const micOpen = v.state === "listening" || v.state === "teaching";
  // While the student speaks: "…" until the first partial, then the live partial, then the final.
  const studentWords = hearing ? v.partial : v.partial || v.final;
  const appSpeaking = v.state === "speaking" || v.state === "thinking";
  const caption = appSpeaking ? v.appCaption : studentWords || (hearing ? "" : v.appCaption);
  const who = appSpeaking || (!studentWords && !hearing && v.appCaption) ? me?.assistant_name || "Thunai" : me?.display_name || "You";
  return (
    <section aria-label="Voice" className={cn("flex shrink-0 flex-col items-center gap-3 rounded-[28px] bg-gradient-to-b from-white to-[#eef8ea] shadow-soft", compact ? "px-4 py-4" : "px-4 py-5", fill && "h-full justify-center gap-5 px-6 py-8")}>
      <Orb state={v.state} size={compact ? 84 : fill ? 200 : 140} level={v.level} hearing={hearing} />
      {/* Laptop: the bottom bar and the rail (which hold the mic elsewhere) are hidden. */}
      {fill && <MicFab className="size-20 shrink-0" />}
      <div className="flex flex-col items-center gap-0.5" aria-live="polite">
        <span className="text-xs font-bold uppercase tracking-[.5px] text-primary">{label}</span>
      </div>
      {micOpen && <LevelWave level={v.level} active={hearing || v.level > 0.02} />}
      {v.state === "thinking" && <div className="linear-progress w-40" role="progressbar" aria-label="Thinking" />}
      <div className="w-full shrink-0 rounded-[20px] border border-outline-variant bg-white px-4 py-3">
        <small className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-ink-2">{caption || (hearing && !appSpeaking) ? who : t("voice.captions")}</small>
        {v.state === "thinking" ? (
          <CaptionDots />
        ) : caption ? (
          <p className="ta m-0 text-[22px] leading-snug">
            {caption}
          </p>
        ) : hearing && !appSpeaking ? (
          <CaptionDots />
        ) : (
          <p className="m-0 text-[17px] leading-snug text-ink-2">
            {t(v.keyNotSet ? "voice.off" : v.ready ? "voice.tapMicWords" : "voice.connecting")}
          </p>
        )}
      </div>      {v.state !== "idle" && (
        <button type="button" onClick={v.state === "speaking" ? v.interrupt : v.stop} className="inline-flex min-h-12 items-center gap-2 rounded-full border-[1.5px] border-outline-variant bg-white px-5 font-semibold text-ink hover:bg-surface-mid">
          {v.state === "speaking" ? <Hand className="size-5" /> : <Square className="size-4" fill="currentColor" />}
          {t(v.state === "speaking" ? "voice.interrupt" : "voice.stop")}
        </button>
      )}
      <HintChip>{t(dest.hintKey)}</HintChip>
      {!HAS_REAL_VOICE && <span className="text-center text-xs text-ink-2">Voice preview: the mic steps through the orb states. No audio yet.</span>}
    </section>
  );
}

/** Route transition. The outlet is captured per render so the exiting copy keeps showing the
 *  OLD screen (an <Outlet/> inside AnimatePresence would mount the new screen twice). */
function PageTransition() {
  const { pathname } = useLocation();
  const children = useOutlet();
  const reduce = useReducedMotion();
  return (
    <AnimatePresence mode="wait" initial={false}>
      <motion.div
        key={pathname}
        className="flex min-w-0 flex-col gap-4"
        initial={reduce ? { opacity: 0 } : { opacity: 0, x: 18 }}
        animate={{ opacity: 1, x: 0 }}
        exit={reduce ? { opacity: 0 } : { opacity: 0, x: -18 }}
        transition={{ duration: 0.3, ease: [0.2, 0, 0, 1] }}
      >
        {children}
      </motion.div>
    </AnimatePresence>
  );
}

/** What the voice changed (to-dos, notes, progress, the profile) shows at once. */
function DataRefresher() {
  const voice = useVoiceState();
  const { refresh } = useSession();
  useEffect(
    () =>
      voice.onMessage?.((m) => {
        if (m.type !== "data.changed") return;
        if (Array.isArray(m.kinds) && m.kinds.includes("profile")) void refresh();
        dataChanged();
      }),
    [voice.onMessage, refresh], // eslint-disable-line react-hooks/exhaustive-deps
  );
  return null;
}

export function AppShell() {
  return (
    <ChatProvider>
      <DataRefresher />
      <ScreenReporter />
      <ShellLayout />
    </ChatProvider>
  );
}

/** Topic chips for the empty thread: the first few real topics of the student's class. */
export function useSuggestions(): Suggestion[] {
  const { me } = useSession();
  const [list, setList] = useState<Suggestion[]>([]);
  useEffect(() => {
    if (!me) return;
    api
      .topics(me.class, me.medium)
      .then((r) => setList(r.topics.slice(0, 3).map((t) => ({ id: t.id, title_en: t.title_en, title_ta: t.title_ta }))))
      .catch(() => setList([]));
  }, [me?.class, me?.medium]); // eslint-disable-line react-hooks/exhaustive-deps
  return list;
}

/** Laptop and tablet: a small talk dock at the bottom centre (orb state, live caption, mic). */
function TalkDock() {
  const { t } = useT();
  const v = useVoiceState();
  const nav = useNavigate();
  const onMic = useMicAction();
  const hearing = !!v.hearing;
  const label = t(v.connecting ? "orb.connecting" : hearing ? "orb.hearing" : ORB_LABEL[v.state]);
  const line = v.state === "speaking" || v.state === "thinking" ? v.appCaption : v.partial || "";
  return (
    // In the page flow at the end of the content and sticky to the bottom: it never covers a card.
    <div data-dock className="sticky bottom-4 z-30 mx-auto mt-4 hidden w-full max-w-[560px] items-center gap-3 rounded-full border border-white/70 bg-white/90 py-2 pl-3 pr-2 shadow-lift backdrop-blur-xl md:flex">
      <ThunaiFace state={v.state} level={v.level} hearing={hearing} size={40} />
      <button type="button" onClick={() => nav("/app/talk")} className="min-w-0 flex-1 text-left" aria-label="Open Talk">
        <span className="block text-[11px] font-bold uppercase tracking-[.5px] text-primary">{label}</span>
        <span className="ta block truncate text-[14px] text-ink-2">{v.state === "thinking" ? "…" : line || t(v.keyNotSet ? "voice.offType" : "voice.tapMic")}</span>
      </button>
      {v.state === "speaking" && (
        <button type="button" onClick={v.interrupt} className="grid size-11 shrink-0 place-items-center rounded-full border border-outline-variant bg-white" aria-label="Interrupt">
          <Hand className="size-5" />
        </button>
      )}
        <button type="button" onClick={onMic} aria-label={v.state === "idle" ? "Talk" : "Stop"} aria-pressed={v.state !== "idle"} className="grid size-12 shrink-0 place-items-center rounded-full bg-primary text-white shadow-[0_6px_14px_rgba(46,125,50,.35)]">
          {v.state === "idle" ? <Mic className="size-6" /> : <Square className="size-5" fill="currentColor" />}
        </button>
    </div>
  );
}

function ShellLayout() {
  const [drawer, setDrawer] = useState(false);
  const { pathname } = useLocation();
  const { health, missingKeys } = useSession();
  const voice = useVoiceState();
  // Talk and Ask a doubt have their own input and mic in the panel: no second voice bar there.
  const onTalk = pathname.startsWith("/app/talk") || pathname.startsWith("/app/doubt");
  useEffect(() => {
    // A code from the voice socket: one friendly line in the display language, never the code.
    if (voice.error && !SILENT_CODES.has(voice.error)) toast(friendlyError(voice.error));
  }, [voice.error]);
  // The server says the voice credit is used up: say so kindly; typing, saved clips and pages still work.
  const [creditOut, setCreditOut] = useState(false);
  useEffect(() => voice.onMessage?.((m) => { if (m.type === "notice" && m.code === "voice_credit_out") setCreditOut(true); }), [voice.onMessage]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="min-h-dvh bg-surface">
      <TopBar onMenu={() => setDrawer(true)} />
      <NavRail />
      <div className="md:ml-24">
        <main className={cn("gutter flex w-full min-w-0 flex-col gap-4 pt-4 xl:px-8 xl:pt-6 2xl:px-10", onTalk ? "pb-4" : "pad-bottom-bar md:pb-4")}>
          <KeyBanner missing={missingKeys} demo={!!health?.demo_mode} />
          {(creditOut || health?.budget_exhausted) && (
            <div role="status" className="flex shrink-0 items-start gap-3 rounded-[20px] bg-tertiary-container px-4 py-3 text-[14px] text-on-tertiary-container">
              <MicOff className="mt-0.5 size-5 shrink-0" aria-hidden />
              <p className="m-0"><b>The voice credit is used up for now.</b> You can still type your doubts and read your notes.</p>
            </div>
          )}
          <div className="grid min-w-0 grid-cols-1">
            <PageTransition />
          </div>
          {!onTalk && <TalkDock />}
        </main>
      </div>
      <BottomBar />
      <Drawer open={drawer} onOpenChange={setDrawer} />
    </div>
  );
}
