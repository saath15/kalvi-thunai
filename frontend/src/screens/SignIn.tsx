// The login page: username and password (or PIN), "Forgot password?" (a parent sets a new one with
// the parent PIN), "Create an account", and a parent sign-in. It also tells a new device which
// family it belongs to, so the picker then lists the brothers and sisters too.
import { useEffect, useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { ArrowLeft, Eye, EyeOff, KeyRound, LogIn, UserPlus, Users } from "lucide-react";
import { AuthSplit } from "@/components/AuthSplit";
import { LanguageSwitch } from "@/components/LanguageSwitch";
import { ThemeSwitch } from "@/components/ThemeSwitch";
import { Button } from "@/components/ui/button";
import { cn } from "@/components/ui/utils";
import { api, ApiError, describeError } from "@/lib/api";
import { cleanPinInput } from "@/lib/signup";
import { useT } from "@/i18n";
import { useSession } from "@/state/session";

type Mode = "student" | "parent" | "reset";

export default function SignIn() {
  const nav = useNavigate();
  const [params] = useSearchParams();
  const { setMe } = useSession();
  const { t, d, taClass, lang } = useT();
  const [mode, setMode] = useState<Mode>(params.get("as") === "parent" ? "parent" : "student");
  const [username, setUsername] = useState("");
  const [secret, setSecret] = useState("");
  const [fresh, setFresh] = useState(""); // the new password, when a parent resets it
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ en: string; ta?: string } | null>(null);
  const [lockedFor, setLockedFor] = useState(0);

  useEffect(() => {
    if (lockedFor <= 0) return;
    const timer = setInterval(() => setLockedFor((s) => Math.max(0, s - 1)), 1000);
    return () => clearInterval(timer);
  }, [lockedFor > 0]); // eslint-disable-line react-hooks/exhaustive-deps

  const pinMode = mode !== "student";
  const valid = username.trim().length >= 3 && (pinMode ? /^\d{4}$/.test(secret) : secret.length >= 1) && (mode !== "reset" || fresh.length >= 4);

  const change = (m: Mode) => {
    setMode(m);
    setSecret("");
    setFresh("");
    setError(null);
  };

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!valid || busy || lockedFor > 0) return;
    setBusy(true);
    setError(null);
    try {
      if (mode === "student") {
        setMe(await api.login({ username: username.trim() }, secret));
        nav("/app/home", { replace: true });
      } else if (mode === "parent") {
        await api.parentLogin(username.trim(), secret);
        nav("/profiles", { replace: true });
      } else {
        const type = /^\d{4}$/.test(fresh) ? "pin" : "password";
        await api.resetPassword(username.trim(), secret, type, fresh);
        setMe(await api.login({ username: username.trim() }, fresh));
        nav("/app/home", { replace: true });
      }
    } catch (err) {
      if (mode !== "reset") setSecret("");
      if (err instanceof ApiError && err.kind === "locked") {
        setLockedFor(err.retryAfter ?? 60);
        setError(describeError(err));
      } else if (err instanceof ApiError && (err.kind === "unauthorized" || err.kind === "forbidden")) {
        // one message for an unknown username and a wrong secret
        setError(
          mode === "student"
            ? { en: "That username or password is not right.", ta: "பயனர்பெயர் அல்லது கடவுச்சொல் தவறு." }
            : { en: "That username or parent PIN is not right.", ta: "பயனர்பெயர் அல்லது பெற்றோர் PIN தவறு." },
        );
      } else setError(describeError(err));
    } finally {
      setBusy(false);
    }
  };

  const tab = (m: Mode, label: string) => (
    <button type="button" role="tab" aria-selected={mode === m} onClick={() => change(m)} className={cn("h-11 flex-1 rounded-full text-[15px] font-semibold", mode === m ? "bg-primary text-white" : "text-ink-2")}>
      {label}
    </button>
  );
  const secretLabel = mode === "student" ? "Password or PIN" : "Parent PIN (4 numbers)";

  return (
    <AuthSplit>
      <form onSubmit={submit} className="gutter mx-auto flex min-h-dvh w-full max-w-[480px] flex-col justify-center gap-4 py-6 xl:max-w-[520px]">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <button type="button" onClick={() => (mode === "reset" ? change("student") : nav("/profiles"))} className="-ml-2 grid size-12 place-items-center rounded-full hover:bg-surface-mid" aria-label="Back">
            <ArrowLeft className="size-6" />
          </button>
          <LanguageSwitch />
          <ThemeSwitch />
        </div>
        <div className="flex flex-col gap-1 text-center">
          <h1 className={cn("m-0 text-[28px] font-bold", taClass)} lang={lang}>{mode === "reset" ? t("signin.reset") : t("signin.title")}</h1>
          {mode === "reset" && <p className={cn("m-0 text-ink-2", taClass)} lang={lang}>{t("signin.resetHow")}</p>}
        </div>
        {mode !== "reset" && (
          <div role="tablist" className="flex gap-1 rounded-full bg-surface-mid p-1">
            {tab("student", "Student")}
            {tab("parent", "Parent")}
          </div>
        )}
        <label className="flex flex-col gap-1.5">
          <span className="text-[13px] font-semibold text-ink-2">{mode === "parent" ? "One of your children's usernames" : "Your username"}</span>
          <span className="flex h-14 items-center gap-2 rounded-2xl border-[1.5px] border-outline bg-white px-4 focus-within:border-primary">
            <input className="min-w-0 flex-1 bg-transparent text-lg outline-none" autoComplete="username" autoCapitalize="none" spellCheck={false} autoFocus value={username} onChange={(e) => setUsername(e.target.value)} />
          </span>
        </label>
        <label className="flex flex-col gap-1.5">
          <span className="text-[13px] font-semibold text-ink-2">{secretLabel}</span>
          <span className={cn("flex h-14 items-center rounded-2xl border-[1.5px] bg-white px-4 focus-within:border-primary", error ? "border-error" : "border-outline")}>
            <input className="min-w-0 flex-1 bg-transparent text-lg outline-none" type={show ? "text" : "password"} inputMode={pinMode ? "numeric" : "text"} autoComplete={pinMode ? "off" : "current-password"} value={secret} disabled={lockedFor > 0} onChange={(e) => setSecret(pinMode ? cleanPinInput(e.target.value) : e.target.value)} aria-invalid={!!error} aria-describedby="signin-error" />
            <button type="button" onClick={() => setShow((s) => !s)} className="-mr-2 grid size-12 place-items-center rounded-full text-ink-2" aria-label={show ? "Hide" : "Show"}>
              {show ? <EyeOff className="size-5" /> : <Eye className="size-5" />}
            </button>
          </span>
        </label>
        {mode === "reset" && (
          <label className="flex flex-col gap-1.5">
            <span className="text-[13px] font-semibold text-ink-2">{t("signin.newPassword")}</span>
            <span className="flex h-14 items-center rounded-2xl border-[1.5px] border-outline bg-white px-4 focus-within:border-primary">
              <input className="min-w-0 flex-1 bg-transparent text-lg outline-none" type={show ? "text" : "password"} autoComplete="new-password" value={fresh} onChange={(e) => setFresh(e.target.value)} />
            </span>
          </label>
        )}
        {mode === "student" && (
          <button type="button" onClick={() => change("reset")} className="-mt-1 self-end text-[14px] font-semibold text-primary underline">
            {t("signin.forgot")}
          </button>
        )}
        <div id="signin-error" aria-live="assertive">
          {error && (
            <div className="rounded-2xl bg-error-container px-4 py-3 text-on-error-container">
              <p className="m-0 font-semibold">{error.en}</p>
              {d === "ta" && error.ta && <p className="ta m-0 text-[15px]" lang="ta">{error.ta}</p>}
              {lockedFor > 0 && <p className="m-0 mt-1 text-sm tabular-nums">Unlocks in {Math.floor(lockedFor / 60)}:{String(lockedFor % 60).padStart(2, "0")}</p>}
            </div>
          )}
        </div>
        <Button type="submit" size="lg" disabled={!valid || busy || lockedFor > 0} className="w-full">
          {mode === "reset" ? <KeyRound /> : <LogIn />}
          {busy ? "Checking…" : mode === "reset" ? t("signin.setAndGo") : "Sign in"}
        </Button>
        <div className="flex flex-wrap items-center justify-center gap-2">
          <Button type="button" variant="outline" onClick={() => nav("/signup")}>
            <UserPlus />
            {t("signin.create")}
          </Button>
          <Button type="button" variant="ghost" onClick={() => nav("/profiles?stay=1")}>
            <Users />
            {t("signin.picker")}
          </Button>
        </div>
        {mode === "parent" && <p className="m-0 text-center text-sm text-ink-2">After this, the picker shows all your children on this device.</p>}
      </form>
    </AuthSplit>
  );
}
