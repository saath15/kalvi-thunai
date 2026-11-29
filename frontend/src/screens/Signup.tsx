// Sign-up: ONE question per screen with a progress bar. Answers can be typed, or spoken where
// it makes sense (read back for a yes). Passwords and PINs are typed only, never spoken.
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { motion, AnimatePresence, useReducedMotion } from "motion/react";
import { ArrowLeft, ArrowRight, Check, Eye, EyeOff, Lock, Mic, MicOff, PartyPopper, RefreshCw, School, ShieldCheck, X } from "lucide-react";
import { AuthSplit } from "@/components/AuthSplit";
import { AvatarTile } from "@/components/bits";
import { Orb } from "@/components/Orb";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { cn } from "@/components/ui/utils";
import { api, ApiError, describeError, TN_BOARD, type Medium, type TalkLanguage } from "@/lib/api";
import { AVATARS } from "@/lib/avatars";
import {
  applyParsed,
  applySuggestions,
  cleanPinInput,
  cleanUsernameInput,
  emptyDraft,
  firstInvalid,
  nextStep,
  pinAllowed,
  prevStep,
  progressFor,
  SPEAKABLE,
  stepIndex,
  STEP_ORDER,
  toSignupBody,
  validateStep,
  type ParentPinMode,
  type SignupDraft,
  type StepId,
} from "@/lib/signup";
import { useSession } from "@/state/session";
import { useVoiceState } from "@/state/voice";
import { useEvaluation } from "@/lib/evaluation";

const TOTAL = STEP_ORDER.length - 1; // the welcome screen is not a question

function Choice({ selected, onClick, children, className, disabled }: { selected: boolean; onClick: () => void; children: ReactNode; className?: string; disabled?: boolean }) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      aria-pressed={selected}
      className={cn(
        "flex min-h-14 items-center gap-3 rounded-[20px] border-[1.5px] px-4 text-left font-semibold transition-colors duration-200 disabled:cursor-not-allowed disabled:opacity-60",
        selected ? "border-primary bg-primary text-white" : "border-outline-variant bg-white text-ink hover:bg-surface-low",
        className,
      )}
    >
      {children}
    </button>
  );
}

function TextField({ label, value, onChange, placeholder, icon, autoFocus, maxLength, type = "text", inputMode, autoComplete, trailing, invalid }: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  icon?: ReactNode;
  autoFocus?: boolean;
  maxLength?: number;
  type?: string;
  inputMode?: "text" | "numeric";
  autoComplete?: string;
  trailing?: ReactNode;
  invalid?: boolean;
}) {
  return (
    <label className="flex flex-col gap-1.5">
      <span className="text-[13px] font-semibold text-ink-2">{label}</span>
      <span className={cn("flex h-14 items-center gap-2 rounded-2xl border-[1.5px] bg-white px-4 focus-within:border-primary", invalid ? "border-error" : "border-outline")}>
        <input
          className="min-w-0 flex-1 bg-transparent text-lg outline-none placeholder:text-outline"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          autoFocus={autoFocus}
          maxLength={maxLength}
          type={type}
          inputMode={inputMode}
          autoComplete={autoComplete}
          aria-invalid={invalid}
        />
        {trailing}
        {icon && <span className="shrink-0 text-ink-2">{icon}</span>}
      </span>
    </label>
  );
}

/** Mic for a spoken answer: listen, parse on the server, read back, wait for a yes. */
function VoiceAnswer({ step, draft, onAccept, example }: { step: StepId; draft: SignupDraft; onAccept: (patch: Partial<SignupDraft>) => void; example: string }) {
  const voice = useVoiceState();
  const [phase, setPhase] = useState<"idle" | "listening" | "parsing" | "confirm" | "error">("idle");
  const [readback, setReadback] = useState("");
  const [heard, setHeard] = useState("");
  const [pending, setPending] = useState<Partial<SignupDraft> | null>(null);
  const [msg, setMsg] = useState("");
  const canListen = voice.ready && !!voice.listenOnce && !voice.keyNotSet;

  const listen = async () => {
    if (!canListen || !voice.listenOnce) return;
    setMsg("");
    setPhase("listening");
    try {
      const transcript = (await voice.listenOnce({ timeoutMs: 12000 })).trim();
      if (!transcript) {
        setPhase("error");
        setMsg("I did not hear anything. Try again, or type it.");
        return;
      }
      setHeard(transcript);
      setPhase("parsing");
      const r = await api.parseOnboarding(step, transcript, { name: draft.name, class: draft.class });
      if (r.needs_retry || r.value === null) {
        setPhase("error");
        setMsg(r.readback_ta || "I could not catch that. Try again, or type it.");
        return;
      }
      const patch = applyParsed(step, r.value, draft);
      if (!patch) {
        setPhase("error");
        setMsg("I could not catch that. Try again, or type it.");
        return;
      }
      setPending(patch);
      setReadback(r.readback_ta || String(r.value));
      setPhase("confirm");
    } catch (err) {
      setPhase("error");
      setMsg(err instanceof ApiError && err.kind === "key_not_set" ? "Key not set: speaking needs a provider key. Please type it." : describeError(err).en);
    }
  };

  if (!canListen) {
    return (
      <div className="flex shrink-0 items-center gap-3.5 rounded-[20px] border border-dashed border-outline-variant bg-white px-4 py-3.5">
        <span className="grid size-[52px] shrink-0 place-items-center rounded-full bg-surface-mid text-ink-2">
          <MicOff className="size-6" />
        </span>
        <div className="min-w-0">
          <b className="block text-[15px]">{voice.keyNotSet ? "Key not set: speaking is off" : "Voice answers are coming soon"}</b>
          <span className="block text-[13px] text-ink-2">{voice.keyNotSet ? "Speaking needs a provider key on the server. Please type it." : <>Type it for now. Soon you can just say: {example}</>}</span>
        </div>
      </div>
    );
  }
  return (
    <div className="flex shrink-0 flex-col gap-3 rounded-[20px] border border-dashed border-[#9ccf98] bg-white px-4 py-3.5">
      <div className="flex items-center gap-3.5">
        <button type="button" onClick={listen} disabled={phase === "listening" || phase === "parsing"} className="grid size-[52px] shrink-0 place-items-center rounded-full bg-primary text-white shadow-[0_6px_14px_rgba(46,125,50,.3)]" aria-label="Say it">
          <Mic className="size-6" />
        </button>
        <div className="min-w-0">
          <b className="block text-[15px]">{phase === "listening" ? "Listening…" : phase === "parsing" ? "Checking…" : "Or just say it"}</b>
          <span className="block text-[13px] text-ink-2">{phase === "listening" && voice.partial ? voice.partial : example}</span>
        </div>
      </div>
      {phase === "confirm" && (
        <div className="flex flex-col gap-2 rounded-2xl bg-primary-container px-3 py-3 text-on-primary-container">
          <p className="ta m-0 text-xl" lang="ta">{readback}</p>
          <p className="m-0 text-sm">Heard: “{heard}”. Is that right?</p>
          <div className="flex flex-wrap gap-2">
            <Button onClick={() => { if (pending) onAccept(pending); setPhase("idle"); }}>
              <Check />
              Aama, sari
            </Button>
            <Button variant="outline" onClick={() => { setPending(null); setPhase("idle"); }}>
              <X />
              Illa
            </Button>
          </div>
        </div>
      )}
      {phase === "error" && <p className="m-0 text-sm text-error">{msg}</p>}
    </div>
  );
}

const STEP_COPY: Record<StepId, { kicker: string; title: (d: SignupDraft) => string; ta: string; sub?: string; example?: string }> = {
  name: { kicker: "ABOUT YOU", title: () => "What is your name?", ta: "உன் பெயர் என்ன?", example: "“En peru Kavya”" },
  class: { kicker: "ABOUT YOU", title: (d) => `Which class are you in${d.name ? `, ${d.name.split(" ")[0]}` : ""}?`, ta: "எத்தனையாவது படிக்கிற?", sub: "Your lessons follow your class.", example: "“Ettaavathu”" },
  school: { kicker: "ABOUT YOU", title: () => "What is your school's name?", ta: "உன் பள்ளியின் பெயர் என்ன?", example: "“Government school, Madurai”" },
  board: { kicker: "YOUR BOOKS", title: () => "Which board?", ta: "எந்த போர்டு?", sub: "Lessons come from the official textbooks." },
  medium: { kicker: "YOUR BOOKS", title: () => "Which medium do you study in?", ta: "எந்த மீடியம்?", example: "“Tamil medium”" },
  talk: { kicker: "HOW WE TALK", title: () => "How should Kalvi Thunai talk to you?", ta: "எப்படி பேசணும்?", sub: "You can change this later.", example: "“Tanglish-la pesu”" },
  avatar: { kicker: "YOUR LOOK", title: () => "Pick your avatar", ta: "உன் படத்தைத் தேர்ந்தெடு" },
  username: { kicker: "YOUR ACCOUNT", title: () => "Your username", ta: "உன் பயனர் பெயர்", sub: "We suggest one from your name. You can change it." },
  secret: { kicker: "YOUR ACCOUNT", title: () => "Make it yours: set a password", ta: "ரகசிய சொல்", sub: "Type it. Never say it out loud." },
  parentPin: { kicker: "FOR PARENTS", title: () => "Parent PIN", ta: "பெற்றோர் PIN", sub: "Guards reports and settings." },
  consent: { kicker: "FOR PARENTS", title: () => "A parent's okay", ta: "பெற்றோர் அனுமதி" },
  voiceCheck: { kicker: "VOICE CHECK", title: () => "Let's check your voice", ta: "குரல் சோதனை" },
  welcome: { kicker: "", title: (d) => `Vanakkam ${d.name.split(" ")[0]}!`, ta: "வணக்கம்!" },
};

export default function Signup() {
  const nav = useNavigate();
  const reduce = useReducedMotion();
  const voice = useVoiceState();
  const { setMe } = useSession();
  const [d, setD] = useState<SignupDraft>(emptyDraft);
  const [step, setStep] = useState<StepId>("name");
  const [dir, setDir] = useState(1);
  const [touched, setTouched] = useState(false);
  const [mode, setMode] = useState<ParentPinMode>("set");
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const [suggestState, setSuggestState] = useState<"idle" | "loading" | "error">("idle");
  const [submitError, setSubmitError] = useState<{ en: string; ta?: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [showSecret, setShowSecret] = useState(false);
  const [shake, setShake] = useState(0);
  const submitted = useRef(false);

  const patch = (p: Partial<SignupDraft>) => setD((x) => ({ ...x, ...p }));
  const error = validateStep(step, d, mode);
  const copy = STEP_COPY[step];

  useEffect(() => {
    api
      .profiles()
      .then((r) => setMode(r.family_has_parent_pin ? "verify" : "set"))
      .catch(() => setMode("set"));
  }, []);

  // Username suggestions from the server when we reach that step.
  useEffect(() => {
    if (step !== "username" || !d.name.trim()) return;
    let live = true;
    setSuggestState("loading");
    api
      .usernameSuggest(d.name.trim())
      .then((list) => {
        if (!live) return;
        setSuggestions(list);
        setSuggestState("idle");
        setD((x) => ({ ...x, ...applySuggestions(x, list) }));
      })
      .catch(() => {
        if (!live) return;
        setSuggestState("error");
        setD((x) => ({ ...x, ...applySuggestions(x, []) }));
      });
    return () => {
      live = false;
    };
  }, [step, d.name]);

  const go = (to: StepId | null, direction: number) => {
    if (!to) return;
    setDir(direction);
    setTouched(false);
    setSubmitError(null);
    setStep(to);
    window.scrollTo({ top: 0 });
  };

  const submit = async () => {
    const bad = firstInvalid(d, mode);
    if (bad && stepIndex(bad) < stepIndex("voiceCheck")) return go(bad, -1);
    setBusy(true);
    setSubmitError(null);
    try {
      const me = await api.signup(toSignupBody(d));
      submitted.current = true;
      setMe(me);
      go("voiceCheck", 1);
    } catch (err) {
      setShake((n) => n + 1);
      if (err instanceof ApiError && err.code === "username_taken") {
        setSuggestions(err.suggestions);
        setD((x) => ({ ...x, usernameEdited: false, ...applySuggestions({ ...x, usernameEdited: false, username: "" }, err.suggestions) }));
        go("username", -1);
        setSubmitError({ en: "That username is taken. Pick another one.", ta: "இந்த பெயர் ஏற்கனவே இருக்கு." });
      } else if (err instanceof ApiError && err.code === "wrong_parent_pin") {
        go("parentPin", -1);
        setSubmitError({ en: "The parent PIN is not right.", ta: "பெற்றோர் PIN தவறு." });
      } else {
        setSubmitError(describeError(err));
      }
    } finally {
      setBusy(false);
    }
  };

  const onContinue = async () => {
    setTouched(true);
    if (error) {
      setShake((n) => n + 1);
      return;
    }
    if (step === "consent") return submit();
    if (step === "welcome") return nav("/app/home", { replace: true });
    go(nextStep(step), 1);
  };

  const onBack = () => {
    if (submitted.current && stepIndex(step) >= stepIndex("voiceCheck")) return; // account exists now
    const p = prevStep(step);
    if (p) go(p, -1);
    else nav("/profiles");
  };

  const idx = stepIndex(step);
  const body = useMemo(() => {
    switch (step) {
      case "name":
        return (
          <>
            <TextField label="Your name" value={d.name} onChange={(v) => patch({ name: v, usernameEdited: d.usernameEdited })} placeholder="Kavya" autoFocus maxLength={40} autoComplete="given-name" invalid={touched && !!error} />
            <VoiceAnswer step="name" draft={d} onAccept={patch} example={copy.example!} />
          </>
        );
      case "class":
        return (
          <>
            <div className="grid grid-cols-5 gap-2.5">
              {[6, 7, 8, 9, 10].map((c) => (
                <button
                  key={c}
                  type="button"
                  aria-pressed={d.class === c}
                  onClick={() => patch({ class: c, credentialType: pinAllowed(c) ? d.credentialType : "password", secret: "" })}
                  className={cn("flex h-[72px] min-w-0 flex-col items-center justify-center gap-0.5 rounded-[20px] border-[1.5px] text-2xl font-bold", d.class === c ? "border-primary bg-primary text-white" : "border-outline-variant bg-white text-ink")}
                >
                  {c}
                  <small className={cn("text-[11px] font-medium", d.class === c ? "text-[#dff5dc]" : "text-ink-2")}>Std</small>
                </button>
              ))}
            </div>
            <VoiceAnswer step="class" draft={d} onAccept={patch} example={copy.example!} />
          </>
        );
      case "school":
        return (
          <>
            <TextField label="School name" value={d.school} onChange={(v) => patch({ school: v })} placeholder="Government Higher Secondary School" autoFocus maxLength={80} icon={<School className="size-5" />} invalid={touched && !!error} />
            <VoiceAnswer step="school" draft={d} onAccept={patch} example={copy.example!} />
          </>
        );
      case "board":
        return (
          <div className="flex flex-col gap-2.5">
            <Choice selected={d.board === TN_BOARD} onClick={() => patch({ board: TN_BOARD })}>
              <span className="flex-1">
                Tamil Nadu State Board
                <span className="ta block text-sm font-normal opacity-90" lang="ta">தமிழ்நாடு மாநில வாரியம்</span>
              </span>
              {d.board === TN_BOARD && <Check className="size-5" />}
            </Choice>
            <Choice selected={false} onClick={() => {}} disabled>
              <span className="flex-1">CBSE</span>
              <span className="rounded-full bg-surface-mid px-2.5 py-1 text-xs text-ink-2">Coming soon</span>
            </Choice>
          </div>
        );
      case "medium":
        return (
          <>
            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
              {(
                [
                  ["tamil", "Tamil medium", "தமிழ் வழி"],
                  ["english", "English medium", "ஆங்கில வழி"],
                ] as [Medium, string, string][]
              ).map(([v, en, ta]) => (
                <Choice key={v} selected={d.medium === v} onClick={() => patch({ medium: v })}>
                  <span className="flex-1">
                    {en}
                    <span className="ta block text-sm font-normal opacity-90" lang="ta">{ta}</span>
                  </span>
                </Choice>
              ))}
            </div>
            <VoiceAnswer step="medium" draft={d} onAccept={patch} example={copy.example!} />
          </>
        );
      case "talk":
        return (
          <>
            <div className="flex flex-col gap-2.5">
              {(
                [
                  ["tamil", "Tamil", "முழுக்க தமிழில்"],
                  ["tanglish", "Tanglish", "Tamil-um English-um kalandhu"],
                  ["english", "English", "Simple English"],
                ] as [TalkLanguage, string, string][]
              ).map(([v, en, sub]) => (
                <Choice key={v} selected={d.talk === v} onClick={() => patch({ talk: v })}>
                  <span className="flex-1">
                    {en}
                    <span className={cn("block text-sm font-normal opacity-90", v === "tamil" && "ta")}>{sub}</span>
                  </span>
                </Choice>
              ))}
            </div>
            <VoiceAnswer step="talk" draft={d} onAccept={patch} example={copy.example!} />
          </>
        );
      case "avatar":
        return (
          <div className="grid grid-cols-4 gap-3 sm:grid-cols-6">
            {AVATARS.map((a) => (
              <button key={a.id} type="button" aria-pressed={d.avatar === a.id} aria-label={a.label} onClick={() => patch({ avatar: a.id })} className={cn("grid aspect-square min-w-0 place-items-center rounded-[22px] border-[3px] p-1 transition-transform", d.avatar === a.id ? "scale-105 border-primary" : "border-transparent")}>
                <AvatarTile avatar={a.id} size={60} radius={18} className="max-w-full" />
              </button>
            ))}
          </div>
        );
      case "username":
        return (
          <>
            <TextField
              label="Username"
              value={d.username}
              onChange={(v) => patch({ username: cleanUsernameInput(v), usernameEdited: true })}
              autoFocus
              autoComplete="username"
              invalid={touched && !!error}
              trailing={suggestState === "loading" ? <RefreshCw className="size-5 animate-spin text-ink-2" aria-label="Loading suggestions" /> : null}
            />
            {suggestions.length > 0 && (
              <div className="flex flex-col gap-2">
                <span className="text-[13px] font-semibold text-ink-2">Free usernames</span>
                <div className="flex flex-wrap gap-2">
                  {suggestions.map((s) => (
                    <button key={s} type="button" onClick={() => patch({ username: s, usernameEdited: true })} aria-pressed={d.username === s} className={cn("min-h-12 rounded-full border px-4 text-[15px] font-medium", d.username === s ? "border-transparent bg-secondary" : "border-outline-variant bg-white")}>
                      {s}
                    </button>
                  ))}
                </div>
              </div>
            )}
            {suggestState === "error" && <p className="m-0 text-sm text-ink-2">Could not get suggestions. Type one: small letters and numbers.</p>}
          </>
        );
      case "secret":
        return (
          <>
            {pinAllowed(d.class) && (
              <div className="grid grid-cols-2 gap-2.5">
                <Choice selected={d.credentialType === "password"} onClick={() => patch({ credentialType: "password", secret: "" })}>
                  Password
                </Choice>
                <Choice selected={d.credentialType === "pin"} onClick={() => patch({ credentialType: "pin", secret: "" })}>
                  4-number PIN
                </Choice>
              </div>
            )}
            <TextField
              label={d.credentialType === "pin" ? "PIN (4 numbers)" : "Password (at least 6 characters)"}
              value={d.secret}
              onChange={(v) => patch({ secret: d.credentialType === "pin" ? cleanPinInput(v) : v })}
              type={showSecret ? "text" : "password"}
              inputMode={d.credentialType === "pin" ? "numeric" : "text"}
              autoComplete="new-password"
              autoFocus
              invalid={touched && !!error}
              trailing={
                <button type="button" onClick={() => setShowSecret((s) => !s)} className="-mr-2 grid size-12 place-items-center rounded-full text-ink-2" aria-label={showSecret ? "Hide" : "Show"}>
                  {showSecret ? <EyeOff className="size-5" /> : <Eye className="size-5" />}
                </button>
              }
            />
            <p className="m-0 flex items-center gap-2 text-sm text-ink-2">
              <Lock className="size-4 shrink-0" /> Typed only. Kalvi Thunai never asks you to say it.
            </p>
          </>
        );
      case "parentPin":
        return mode === "set" ? (
          <>
            <p className="m-0 text-ink-2">Set once for the whole family. A parent types it; it protects reports, settings and deleting a profile.</p>
            <TextField label="Parent PIN (4 numbers)" value={d.parentPin} onChange={(v) => patch({ parentPin: cleanPinInput(v) })} type="password" inputMode="numeric" autoComplete="new-password" autoFocus invalid={touched && !!error} />
            <TextField label="Type it again" value={d.parentPinConfirm} onChange={(v) => patch({ parentPinConfirm: cleanPinInput(v) })} type="password" inputMode="numeric" autoComplete="new-password" invalid={touched && !!error} />
          </>
        ) : (
          <>
            <p className="m-0 text-ink-2">This family already has a parent PIN. Ask a parent to type it to add a new student.</p>
            <TextField label="Parent PIN" value={d.parentPin} onChange={(v) => patch({ parentPin: cleanPinInput(v) })} type="password" inputMode="numeric" autoComplete="off" autoFocus invalid={touched && !!error} />
          </>
        );
      case "consent":
        return (
          <div className="flex flex-col gap-3">
            <div className="rounded-[20px] border border-outline-variant bg-white px-4 py-3 text-[15px] leading-relaxed text-ink-2">
              <p className="m-0">Kalvi Thunai listens when the mic is on, to teach and to check what was understood.</p>
              <ul className="m-0 mt-2 flex list-disc flex-col gap-1 pl-5">
                <li>Voice is stored only as text transcripts, never as audio recordings.</li>
                <li>Each child's reports are kept under their own profile on this family account.</li>
                <li>A parent can delete a profile any time with the parent PIN.</li>
              </ul>
            </div>
            <label className="flex min-h-14 cursor-pointer items-center gap-3 rounded-[20px] border-[1.5px] border-outline-variant bg-white px-4">
              <input type="checkbox" className="size-6 shrink-0 accent-[#2e7d32]" checked={d.consent} onChange={(e) => patch({ consent: e.target.checked })} />
              <span className="font-semibold">I am a parent or guardian and I agree.</span>
            </label>
          </div>
        );
      case "voiceCheck":
        return (
          <div className="flex flex-col items-center gap-4 text-center">
            <Orb state={voice.state} size={110} level={voice.level} />
            <div className="w-full rounded-[20px] border border-outline-variant bg-white px-4 py-3">
              <p className="m-0 text-sm font-semibold text-ink-2">Say this:</p>
              <p className="ta m-0 text-[24px] font-semibold" lang="ta">“வணக்கம் கல்வித் துணை”</p>
              <p className="m-0 text-sm text-ink-2">Sollu: “Vanakkam Kalvi Thunai”</p>
            </div>
            {voice.ready && voice.listenOnce ? (
              <Button
                size="lg"
                onClick={async () => {
                  try {
                    const t = await voice.listenOnce!({ timeoutMs: 8000 });
                    patch({ voiceChecked: !!t.trim() });
                  } catch {
                    patch({ voiceChecked: false });
                  }
                }}
              >
                <Mic />
                {d.voiceChecked ? "Heard you!" : "Tap and say it"}
              </Button>
            ) : (
              <p className="m-0 text-sm text-ink-2">The voice check comes with the voice update. You can skip it for now.</p>
            )}
          </div>
        );
      case "welcome":
        return (
          <div className="flex flex-col items-center gap-4 text-center">
            <motion.div initial={reduce ? false : { scale: 0.6, rotate: -10 }} animate={{ scale: 1, rotate: 0 }} transition={{ type: "spring", bounce: 0.5 }}>
              <AvatarTile avatar={d.avatar} name={d.name} size={110} radius={34} />
            </motion.div>
            <PartyPopper className="size-8 text-primary" aria-hidden />
            <p className="ta m-0 text-[22px]" lang="ta">வணக்கம் {d.name.split(" ")[0]}! உன் கல்வித் துணை தயார்.</p>
            <p className="m-0 text-ink-2">Class {d.class} · {d.medium === "tamil" ? "Tamil" : "English"} medium · {d.school}</p>
          </div>
        );
    }
  }, [step, d, touched, error, mode, suggestions, suggestState, showSecret, voice, reduce, copy.example]);

  const evaluation = useEvaluation();
  const continueLabel = step === "consent" ? (busy ? "Creating…" : evaluation?.enabled ? "Create test student profile" : "Create profile") : step === "welcome" ? "Start learning" : step === "voiceCheck" ? (d.voiceChecked ? "Continue" : "Skip for now") : "Continue";

  return (
    <AuthSplit aside={<StepList current={step} />}>
      <div className="gutter mx-auto flex min-h-dvh w-full max-w-[560px] flex-col gap-4 pb-7 pt-5 xl:min-h-0 xl:max-w-[620px] xl:py-10">
        {step !== "welcome" && (
          <div className="flex shrink-0 items-center gap-2">
            <button type="button" onClick={onBack} className="-ml-2 grid size-12 shrink-0 place-items-center rounded-full hover:bg-surface-mid disabled:opacity-40" aria-label="Back" disabled={submitted.current && idx >= stepIndex("voiceCheck")}>
              <ArrowLeft className="size-6" />
            </button>
            <Progress value={progressFor(step)} className="flex-1" aria-label={`Step ${idx + 1} of ${TOTAL}`} />
            <span className="shrink-0 text-[13px] font-semibold tabular-nums text-ink-2">
              {idx + 1} of {TOTAL}
            </span>
          </div>
        )}
        <AnimatePresence mode="wait" initial={false} custom={dir}>
          <motion.div
            key={step}
            custom={dir}
            initial={reduce ? { opacity: 0 } : { opacity: 0, x: 24 * dir }}
            animate={{ opacity: 1, x: 0 }}
            exit={reduce ? { opacity: 0 } : { opacity: 0, x: -24 * dir }}
            transition={{ duration: 0.3, ease: [0.2, 0, 0, 1] }}
            className="flex flex-1 flex-col gap-4"
          >
            {copy.kicker && <span className="shrink-0 text-[13px] font-semibold tracking-[.3px] text-ink-2">{copy.kicker}</span>}
            <div className="flex shrink-0 flex-col gap-1">
              <h1 className="text-[28px] font-bold">{copy.title(d)}</h1>
              <p className="ta m-0 text-lg text-primary" lang="ta">{copy.ta}</p>
              {copy.sub && <p className="m-0 text-ink-2">{copy.sub}</p>}
              {step === "secret" && d.credentialType === "pin" && <p className="m-0 text-ink-2">Class 6 and 7 can use a 4-number PIN.</p>}
            </div>
            <div key={shake} className={cn("flex shrink-0 flex-col gap-4", shake > 0 && touched && error && "shake")}>
              {body}
            </div>
            <div aria-live="polite" className="shrink-0">
              {touched && error && <p className="m-0 font-medium text-error">{error}</p>}
              {submitError && (
                <div role="alert" className="rounded-2xl bg-error-container px-4 py-3 text-on-error-container">
                  <p className="m-0 font-semibold">{submitError.en}</p>
                  {submitError.ta && <p className="ta m-0 text-[15px]" lang="ta">{submitError.ta}</p>}
                </div>
              )}
            </div>
            <div className="flex-1 xl:hidden" />
          </motion.div>
        </AnimatePresence>
        <Button size="lg" className="w-full shrink-0" onClick={onContinue} disabled={busy}>
          {step === "consent" ? <ShieldCheck /> : null}
          {continueLabel}
          {step !== "consent" && <ArrowRight />}
        </Button>
        {SPEAKABLE.has(step) && <p className="m-0 shrink-0 text-center text-xs text-ink-2">Passwords and PINs are always typed, never spoken.</p>}
      </div>
    </AuthSplit>
  );
}

const STEP_LABEL: Record<StepId, string> = {
  name: "Name", class: "Class", school: "School", board: "Board", medium: "Medium", talk: "Talk language",
  avatar: "Avatar", username: "Username", secret: "Password or PIN", parentPin: "Parent PIN",
  consent: "Parent says yes", voiceCheck: "Voice check", welcome: "Welcome",
};

/** Laptop only: where you are in the sign-up, with a tick on every finished step. */
function StepList({ current }: { current: StepId }) {
  const at = STEP_ORDER.indexOf(current);
  return (
    <ol aria-label="Sign-up steps" className="m-0 grid w-full max-w-[420px] list-none grid-cols-2 gap-x-6 gap-y-2.5 p-0 text-left">
      {STEP_ORDER.filter((id) => id !== "welcome").map((id) => {
        const k = STEP_ORDER.indexOf(id);
        const done = k < at;
        return (
          <li key={id} aria-current={id === current ? "step" : undefined} className={cn("flex min-w-0 items-center gap-2.5 text-[15px]", id === current ? "font-bold text-primary" : done ? "text-ink" : "text-ink-2")}>
            <span className={cn("grid size-6 shrink-0 place-items-center rounded-full text-xs font-bold", done ? "bg-primary text-white" : id === current ? "border-2 border-primary text-primary" : "border border-outline text-ink-2")} aria-hidden>
              {done ? "✓" : k + 1}
            </span>
            <span className="truncate">{STEP_LABEL[id]}</span>
          </li>
        );
      })}
    </ol>
  );
}
