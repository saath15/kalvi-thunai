// Sign in on a device that does not know the family yet (new phone, cleared cookies): a student
// with their username and password or PIN, or a parent with one child's username and the parent
// PIN. Either one tells the server which family this browser belongs to, so the picker then lists
// the brothers and sisters too.
import { useEffect, useState, type FormEvent } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { ArrowLeft, Eye, EyeOff, LogIn } from "lucide-react";
import { AuthSplit } from "@/components/AuthSplit";
import { Button } from "@/components/ui/button";
import { cn } from "@/components/ui/utils";
import { api, ApiError, describeError } from "@/lib/api";
import { useSession } from "@/state/session";

type Mode = "student" | "parent";

export default function SignIn() {
  const nav = useNavigate();
  const [params] = useSearchParams();
  const { setMe } = useSession();
  const [mode, setMode] = useState<Mode>(params.get("as") === "parent" ? "parent" : "student");
  const [username, setUsername] = useState("");
  const [secret, setSecret] = useState("");
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ en: string; ta?: string } | null>(null);
  const [lockedFor, setLockedFor] = useState(0);

  useEffect(() => {
    if (lockedFor <= 0) return;
    const t = setInterval(() => setLockedFor((s) => Math.max(0, s - 1)), 1000);
    return () => clearInterval(t);
  }, [lockedFor > 0]); // eslint-disable-line react-hooks/exhaustive-deps

  const valid = username.trim().length >= 3 && (mode === "parent" ? /^\d{4}$/.test(secret) : secret.length >= 1);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!valid || busy || lockedFor > 0) return;
    setBusy(true);
    setError(null);
    try {
      if (mode === "student") {
        const me = await api.login({ username: username.trim() }, secret);
        setMe(me);
        nav("/app/home", { replace: true });
      } else {
        await api.parentLogin(username.trim(), secret);
        nav("/profiles", { replace: true });
      }
    } catch (err) {
      setSecret("");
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
    <button
      type="button"
      role="tab"
      aria-selected={mode === m}
      onClick={() => {
        setMode(m);
        setSecret("");
        setError(null);
      }}
      className={cn("h-11 flex-1 rounded-full text-[15px] font-semibold", mode === m ? "bg-primary text-white" : "text-ink-2")}
    >
      {label}
    </button>
  );

  return (
    <AuthSplit>
      <form onSubmit={submit} className="gutter mx-auto flex min-h-dvh w-full max-w-[480px] flex-col gap-5 pb-7 pt-5 xl:min-h-0 xl:max-w-[520px] xl:py-10">
        <button type="button" onClick={() => nav("/profiles")} className="-ml-2 grid size-12 place-items-center rounded-full hover:bg-surface-mid" aria-label="Back">
          <ArrowLeft className="size-6" />
        </button>
        <div className="flex flex-col gap-1 text-center">
          <h1 className="text-[28px] font-bold">Sign in</h1>
          <p className="ta m-0 text-lg text-primary" lang="ta">உள்நுழையவும்</p>
        </div>
        <div role="tablist" className="flex gap-1 rounded-full bg-surface-mid p-1">
          {tab("student", "Student")}
          {tab("parent", "Parent")}
        </div>
        <label className="flex flex-col gap-1.5">
          <span className="text-[13px] font-semibold text-ink-2">{mode === "parent" ? "One of your children's usernames" : "Your username"}</span>
          <input
            className="h-14 rounded-2xl border-[1.5px] border-outline bg-white px-4 text-lg outline-none"
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            autoFocus
            value={username}
            onChange={(e) => setUsername(e.target.value)}
          />
        </label>
        <label className="flex flex-col gap-1.5">
          <span className="text-[13px] font-semibold text-ink-2">{mode === "parent" ? "Parent PIN (4 numbers)" : "Password or PIN"}</span>
          <span className={cn("flex h-14 items-center rounded-2xl border-[1.5px] bg-white px-4", error ? "border-error" : "border-outline")}>
            <input
              className="min-w-0 flex-1 bg-transparent text-lg outline-none"
              type={show ? "text" : "password"}
              inputMode={mode === "parent" ? "numeric" : "text"}
              autoComplete="current-password"
              value={secret}
              disabled={lockedFor > 0}
              onChange={(e) => setSecret(mode === "parent" ? e.target.value.replace(/\D/g, "").slice(0, 4) : e.target.value)}
              aria-invalid={!!error}
              aria-describedby="signin-error"
            />
            <button type="button" onClick={() => setShow((s) => !s)} className="-mr-2 grid size-12 place-items-center rounded-full text-ink-2" aria-label={show ? "Hide" : "Show"}>
              {show ? <EyeOff className="size-5" /> : <Eye className="size-5" />}
            </button>
          </span>
        </label>
        <div id="signin-error" aria-live="assertive" className="min-h-6">
          {error && (
            <div className="rounded-2xl bg-error-container px-4 py-3 text-on-error-container">
              <p className="m-0 font-semibold">{error.en}</p>
              {error.ta && <p className="ta m-0 text-[15px]" lang="ta">{error.ta}</p>}
              {lockedFor > 0 && <p className="m-0 mt-1 text-sm tabular-nums">Unlocks in {Math.floor(lockedFor / 60)}:{String(lockedFor % 60).padStart(2, "0")}</p>}
            </div>
          )}
        </div>
        <div className="flex-1 xl:hidden" />
        <Button type="submit" size="lg" disabled={!valid || busy || lockedFor > 0} className="w-full">
          <LogIn />
          {busy ? "Checking…" : "Sign in"}
        </Button>
        <p className="m-0 text-center text-sm text-ink-2">
          {mode === "parent" ? "After this, the picker shows all your children on this device." : "Forgot it? Ask a parent for help."}
        </p>
      </form>
    </AuthSplit>
  );
}
