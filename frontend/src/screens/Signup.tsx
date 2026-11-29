// Sign-up on one short screen: name, class, book medium, username, password (or a PIN for Class 6
// and 7) and a parent's okay. Typing and tapping only: no microphone before sign-in. Everything else
// is set to a default and changed later in Settings; the parent PIN is set when a parent first opens
// their area.
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { Eye, EyeOff, LogIn, PartyPopper } from "lucide-react";
import { AuthSplit } from "@/components/AuthSplit";
import { LanguageSwitch } from "@/components/LanguageSwitch";
import { ThemeSwitch } from "@/components/ThemeSwitch";
import { Button } from "@/components/ui/button";
import { cn } from "@/components/ui/utils";
import { api, ApiError, describeError } from "@/lib/api";
import { applySuggestions, cleanPinInput, cleanUsernameInput, emptyDraft, localUsername, pinAllowed, toSignupBody, validate, type Field, type SignupDraft } from "@/lib/signup";
import { getChosenDisplay, talkOf, useT } from "@/i18n";
import { useSession } from "@/state/session";

const FIELD_ID: Record<Field, string> = { name: "su-name", class: "su-class", medium: "su-medium", username: "su-user", secret: "su-secret", parentPin: "su-parent", consent: "su-consent" };
const box = "flex h-12 items-center gap-2 rounded-2xl border-[1.5px] bg-white px-4 focus-within:border-primary";

function Label({ id, text, error, children }: { id: string; text: string; error?: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-[13px] font-semibold text-ink-2">{text}</label>
      {children}
      {error && <p id={`${id}-error`} className="m-0 text-[13px] font-medium text-error">{error}</p>}
    </div>
  );
}

export default function Signup() {
  const nav = useNavigate();
  const { setMe } = useSession();
  const { t, d: display, taClass, lang } = useT();
  const [d, setD] = useState<SignupDraft>(emptyDraft);
  const [needsPin, setNeedsPin] = useState(false);
  const [tried, setTried] = useState(false);
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const patch = (p: Partial<SignupDraft>) => setD((x) => ({ ...x, ...p }));
  const errors = tried ? validate(d, needsPin) : ({} as Partial<Record<Field, string>>);

  // A language picked with the switch wins over the book medium for talk and screens.
  useEffect(() => {
    const chosen = getChosenDisplay();
    patch({ talk: chosen ? talkOf(chosen) : null });
  }, [display]);

  useEffect(() => {
    api.profiles().then((r) => setNeedsPin(r.family_has_parent_pin)).catch(() => setNeedsPin(false));
  }, []);

  // A free username from the name, a moment after typing stops.
  useEffect(() => {
    const name = d.name.trim();
    if (!name || d.usernameEdited) return;
    let live = true;
    const wait = setTimeout(() => {
      api
        .usernameSuggest(name)
        .then((list) => live && setD((x) => ({ ...x, ...applySuggestions(x, list) })))
        .catch(() => live && setD((x) => ({ ...x, ...applySuggestions(x, []) })));
    }, 350);
    return () => {
      live = false;
      clearTimeout(wait);
    };
  }, [d.name, d.usernameEdited]);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setTried(true);
    setProblem(null);
    const wrong = validate(d, needsPin);
    const first = (["name", "class", "medium", "username", "secret", "parentPin", "consent"] as const).find((f) => wrong[f]);
    if (first) {
      setProblem(wrong[first] ?? null); // said next to the button too: never a silent refusal
      document.getElementById(FIELD_ID[first])?.scrollIntoView?.({ block: "center" });
      document.getElementById(FIELD_ID[first])?.focus?.();
      return;
    }
    if (busy) return;
    setBusy(true);
    try {
      setMe(await api.signup(toSignupBody(d, needsPin)));
      nav("/app/home", { replace: true });
    } catch (err) {
      if (err instanceof ApiError && err.code === "username_taken") {
        setD((x) => ({ ...x, usernameEdited: true, username: err.suggestions[0] ?? x.username }));
        setProblem(t("signup.taken"));
      } else {
        if (err instanceof ApiError && err.code === "parent_pin_required") setNeedsPin(true);
        setProblem(describeError(err).en);
      }
    } finally {
      setBusy(false);
    }
  };

  const secretLabel = d.credentialType === "pin" ? t("signup.pin") : t("signup.password");
  return (
    <AuthSplit>
      <form onSubmit={submit} noValidate className="gutter mx-auto flex min-h-dvh w-full max-w-[480px] flex-col justify-center gap-3 py-5 xl:max-w-[520px]">
        <div className="flex flex-col items-center gap-2 text-center">
          <div className="flex flex-wrap items-center justify-center gap-2">
            <LanguageSwitch />
            <ThemeSwitch />
          </div>
          <h1 className={cn("m-0 text-[26px] font-bold", taClass)} lang={lang}>{t("signup.title")}</h1>
          <p className={cn("m-0 text-ink-2", taClass)} lang={lang}>{t("signup.sub")}</p>
        </div>

        <Label id="su-name" text={t("signup.name")} error={errors.name}>
          <span className={cn(box, errors.name ? "border-error" : "border-outline")}>
            <input id="su-name" className="min-w-0 flex-1 bg-transparent text-lg outline-none" autoFocus autoComplete="given-name" maxLength={40} value={d.name} onChange={(e) => patch({ name: e.target.value, ...(d.usernameEdited ? {} : { username: localUsername(e.target.value) }) })} aria-invalid={!!errors.name} />
          </span>
        </Label>

        <div className="flex flex-col gap-1">
          <span id="su-class" className="text-[13px] font-semibold text-ink-2">{t("signup.class")}</span>
          <div role="radiogroup" aria-labelledby="su-class" className="flex items-center gap-2">
            {[6, 7, 8, 9, 10].map((c) => (
              <button key={c} type="button" role="radio" aria-checked={d.class === c} onClick={() => patch({ class: c, ...(pinAllowed(c) ? {} : { credentialType: "password" as const }) })} className={cn("h-12 flex-1 rounded-2xl border-[1.5px] text-lg font-bold", d.class === c ? "border-primary bg-primary text-white" : "border-outline-variant bg-white")}>
                {c}
              </button>
            ))}
          </div>
          {errors.class && <p className="m-0 text-[13px] font-medium text-error">{errors.class}</p>}
        </div>

        <div className="flex flex-col gap-1">
          <span id="su-medium" className="text-[13px] font-semibold text-ink-2">{t("signup.medium")}</span>
          <div role="radiogroup" aria-labelledby="su-medium" className="flex gap-2">
            {(["english", "tamil"] as const).map((m) => (
              <button key={m} type="button" role="radio" aria-checked={d.medium === m} onClick={() => patch({ medium: m })} className={cn("h-12 flex-1 rounded-2xl border-[1.5px] font-bold", d.medium === m ? "border-primary bg-primary text-white" : "border-outline-variant bg-white")}>
                {t(m === "tamil" ? "signup.mediumTamil" : "signup.mediumEnglish")}
              </button>
            ))}
          </div>
          {errors.medium && <p className="m-0 text-[13px] font-medium text-error">{errors.medium}</p>}
        </div>

        <Label id="su-user" text={t("signup.username")} error={errors.username}>
          <span className={cn(box, errors.username ? "border-error" : "border-outline")}>
            <input id="su-user" className="min-w-0 flex-1 bg-transparent text-lg outline-none" autoCapitalize="none" spellCheck={false} autoComplete="username" value={d.username} onChange={(e) => patch({ username: cleanUsernameInput(e.target.value), usernameEdited: true })} aria-invalid={!!errors.username} />
          </span>
        </Label>

        <Label id="su-secret" text={secretLabel} error={errors.secret}>
          <span className={cn(box, errors.secret ? "border-error" : "border-outline")}>
            <input id="su-secret" className="min-w-0 flex-1 bg-transparent text-lg outline-none" type={show ? "text" : "password"} inputMode={d.credentialType === "pin" ? "numeric" : "text"} autoComplete="new-password" value={d.secret} onChange={(e) => patch({ secret: d.credentialType === "pin" ? cleanPinInput(e.target.value) : e.target.value })} aria-invalid={!!errors.secret} />
            <button type="button" onClick={() => setShow((s) => !s)} className="-mr-2 grid size-10 place-items-center rounded-full text-ink-2" aria-label={show ? t("signup.hide") : t("signup.show")}>
              {show ? <EyeOff className="size-5" /> : <Eye className="size-5" />}
            </button>
          </span>
        </Label>
        {pinAllowed(d.class) && (
          <button type="button" onClick={() => patch({ credentialType: d.credentialType === "pin" ? "password" : "pin", secret: "" })} className="-mt-1 self-start text-[14px] font-semibold text-primary underline">
            {d.credentialType === "pin" ? t("signup.usePassword") : t("signup.usePin")}
          </button>
        )}

        {needsPin && (
          <Label id="su-parent" text={t("signup.parentPin")} error={errors.parentPin}>
            <span className={cn(box, errors.parentPin ? "border-error" : "border-outline")}>
              <input id="su-parent" className="min-w-0 flex-1 bg-transparent text-lg outline-none" type="password" inputMode="numeric" autoComplete="off" value={d.parentPin} onChange={(e) => patch({ parentPin: cleanPinInput(e.target.value) })} />
            </span>
          </Label>
        )}

        <div className="flex flex-col gap-1">
          <label className="flex items-start gap-3 rounded-2xl border border-outline-variant bg-white px-3 py-2.5">
            <input id="su-consent" type="checkbox" className="mt-0.5 size-5 shrink-0" checked={d.consent} onChange={(e) => patch({ consent: e.target.checked })} />
            <span className={cn("text-[14px]", taClass)} lang={lang}>{t("signup.consent")}</span>
          </label>
          {errors.consent && <p className="m-0 text-[13px] font-medium text-error">{errors.consent}</p>}
        </div>

        <div aria-live="assertive">{problem && <p className="m-0 rounded-2xl bg-error-container px-4 py-2.5 text-on-error-container">{problem}</p>}</div>

        <Button type="submit" size="lg" disabled={busy} className="w-full">
          <PartyPopper />
          {busy ? t("signup.creating") : t("signup.create")}
        </Button>
        <Button type="button" variant="ghost" onClick={() => nav("/signin")}>
          <LogIn />
          {t("signup.have")}
        </Button>
      </form>
    </AuthSplit>
  );
}
