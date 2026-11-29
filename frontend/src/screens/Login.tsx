// Log in to an existing profile: password or 4-digit PIN, clear errors, lockout countdown.
import { useEffect, useState, type FormEvent } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, Eye, EyeOff, LogIn } from "lucide-react";
import { AuthSplit } from "@/components/AuthSplit";
import { AvatarTile } from "@/components/bits";
import { Button } from "@/components/ui/button";
import { cn } from "@/components/ui/utils";
import { api, ApiError, describeError, type ProfileCard } from "@/lib/api";
import { cleanPinInput } from "@/lib/signup";
import { useT } from "@/i18n";
import { useSession } from "@/state/session";

export default function Login() {
  const { id = "" } = useParams();
  const nav = useNavigate();
  const loc = useLocation();
  const { setMe } = useSession();
  const { d } = useT();
  const [profile, setProfile] = useState<ProfileCard | null>((loc.state as { profile?: ProfileCard } | null)?.profile ?? null);
  const [secret, setSecret] = useState("");
  const [show, setShow] = useState(false);
  const [error, setError] = useState<{ en: string; ta?: string } | null>(null);
  const [lockedFor, setLockedFor] = useState(0);
  const [busy, setBusy] = useState(false);
  const [shake, setShake] = useState(0);

  useEffect(() => {
    if (profile) return;
    api
      .profiles()
      .then((r) => setProfile(r.profiles.find((p) => String(p.id) === id) ?? null))
      .catch((err) => setError(describeError(err)));
  }, [id, profile]);

  useEffect(() => {
    if (lockedFor <= 0) return;
    const t = setInterval(() => setLockedFor((s) => Math.max(0, s - 1)), 1000);
    return () => clearInterval(t);
  }, [lockedFor > 0]); // eslint-disable-line react-hooks/exhaustive-deps

  const isPin = profile?.credential_type === "pin";
  const valid = isPin ? /^\d{4}$/.test(secret) : secret.length >= 1;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!valid || busy || lockedFor > 0) return;
    setBusy(true);
    setError(null);
    try {
      const me = await api.login({ profile_id: profile?.id ?? id }, secret);
      setMe(me);
      nav("/app/home", { replace: true });
    } catch (err) {
      setSecret("");
      setShake((n) => n + 1);
      if (err instanceof ApiError && err.kind === "locked") {
        setLockedFor(err.retryAfter ?? 60);
        setError(describeError(err));
      } else if (err instanceof ApiError && err.kind === "unauthorized") {
        const left = err.attemptsLeft;
        setError({
          en: `That ${isPin ? "PIN" : "password"} is not right.${left !== null ? ` ${left} ${left === 1 ? "try" : "tries"} left.` : ""}`,
          ta: isPin ? "PIN தவறு. மறுபடி முயற்சி செய்." : "Password தவறு. மறுபடி முயற்சி செய்.",
        });
      } else setError(describeError(err));
    } finally {
      setBusy(false);
    }
  };

  const mins = Math.floor(lockedFor / 60);
  const secs = lockedFor % 60;
  return (
    <AuthSplit>
      <form onSubmit={submit} className="gutter mx-auto flex min-h-dvh w-full max-w-[480px] flex-col gap-5 pb-7 pt-5 xl:min-h-0 xl:max-w-[520px] xl:py-10">
        <button type="button" onClick={() => nav("/profiles")} className="-ml-2 grid size-12 place-items-center rounded-full hover:bg-surface-mid" aria-label="Back">
          <ArrowLeft className="size-6" />
        </button>
        <div className="flex flex-col items-center gap-3 text-center">
          <AvatarTile avatar={profile?.avatar} name={profile?.display_name} size={88} radius={28} />
          <h1 className="text-[28px] font-bold">{profile ? `Hi ${profile.display_name}!` : "Log in"}</h1>
          <p className="m-0 text-ink-2">{isPin ? "Type your 4-number PIN." : "Type your password."}</p>
        </div>
        <label className="flex flex-col gap-1.5">
          <span className="text-[13px] font-semibold text-ink-2">{isPin ? "PIN" : "Password"}</span>
          <span key={shake} className={cn("flex h-14 items-center rounded-2xl border-[1.5px] bg-white px-4", error ? "border-error" : "border-outline", shake > 0 && "shake")}>
            <input
              className="min-w-0 flex-1 bg-transparent text-lg outline-none"
              type={show ? "text" : "password"}
              inputMode={isPin ? "numeric" : "text"}
              autoComplete="current-password"
              autoFocus
              value={secret}
              disabled={lockedFor > 0}
              onChange={(e) => setSecret(isPin ? cleanPinInput(e.target.value) : e.target.value)}
              aria-invalid={!!error}
              aria-describedby="login-error"
            />
            <button type="button" onClick={() => setShow((s) => !s)} className="-mr-2 grid size-12 place-items-center rounded-full text-ink-2" aria-label={show ? "Hide" : "Show"}>
              {show ? <EyeOff className="size-5" /> : <Eye className="size-5" />}
            </button>
          </span>
        </label>
        <div id="login-error" aria-live="assertive" className="min-h-6">
          {error && (
            <div className="rounded-2xl bg-error-container px-4 py-3 text-on-error-container">
              <p className="m-0 font-semibold">{error.en}</p>
              {d === "ta" && error.ta && <p className="ta m-0 text-[15px]" lang="ta">{error.ta}</p>}
              {lockedFor > 0 && <p className="m-0 mt-1 text-sm tabular-nums">Unlocks in {mins}:{String(secs).padStart(2, "0")}</p>}
            </div>
          )}
        </div>
        <div className="flex-1 xl:hidden" />
        <Button type="submit" size="lg" disabled={!valid || busy || lockedFor > 0} className="w-full">
          <LogIn />
          {busy ? "Checking…" : "Log in"}
        </Button>
        <p className="m-0 text-center text-sm text-ink-2">Forgot it? Ask a parent for help.</p>
      </form>
    </AuthSplit>
  );
}
