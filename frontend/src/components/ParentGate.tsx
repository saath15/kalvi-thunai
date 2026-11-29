// Asks for the family parent PIN (POST /api/family/verify-pin) before showing its children.
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Lock } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/components/ui/utils";
import { api, ApiError, describeError } from "@/lib/api";
import { cleanPinInput } from "@/lib/signup";

let unlockedUntil = 0; // in memory only; the server also sets a short-lived kt_parent cookie

export function ParentGate({ children, what }: { children: ReactNode; what: string }) {
  const [ok, setOk] = useState(() => Date.now() < unlockedUntil);
  const [pin, setPin] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [shake, setShake] = useState(0);
  const [first, setFirst] = useState(false); // no parent PIN yet: the parent sets one now
  const [again, setAgain] = useState("");
  useEffect(() => {
    let live = true;
    api.profiles().then((r) => live && setFirst(!r.family_has_parent_pin)).catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);
  if (ok) return <>{children}</>;
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (pin.length !== 4) return;
    if (first && pin !== again) {
      setShake((n) => n + 1);
      setErr("The two PINs do not match.");
      return;
    }
    setBusy(true);
    setErr(null);
    try {
      if (first) await api.setParentPin(pin);
      const r = await api.verifyParentPin(pin);
      unlockedUntil = Date.now() + (r.expires_in ?? 600) * 1000;
      setOk(true);
    } catch (e2) {
      setPin("");
      setShake((n) => n + 1);
      setErr(e2 instanceof ApiError && e2.kind === "forbidden" ? "That parent PIN is not right." : describeError(e2).en);
    } finally {
      setBusy(false);
    }
  };
  return (
    <form onSubmit={submit} className="flex shrink-0 flex-col items-center gap-3 rounded-[28px] border border-outline-variant bg-white px-5 py-7 text-center shadow-soft">
      <span className="grid size-16 place-items-center rounded-2xl bg-secondary text-on-secondary-container">
        <Lock className="size-7" />
      </span>
      <h2 className="text-xl font-bold">Parents only</h2>
      <p className="m-0 max-w-[40ch] text-[15px] text-ink-2">{first ? `Set a 4-number parent PIN. It guards ${what} and resets a forgotten password.` : `Type the family parent PIN to open ${what}.`}</p>
      <input
        key={shake}
        className={cn("h-14 w-44 rounded-2xl border-[1.5px] bg-white text-center text-2xl tracking-[.5em] outline-none focus:border-primary", err ? "border-error" : "border-outline", shake > 0 && "shake")}
        type="password"
        inputMode="numeric"
        autoComplete="off"
        aria-label="Parent PIN"
        value={pin}
        onChange={(e) => setPin(cleanPinInput(e.target.value))}
      />
      {first && (
        <input className="h-14 w-44 rounded-2xl border-[1.5px] border-outline bg-white text-center text-2xl tracking-[.5em] outline-none focus:border-primary" type="password" inputMode="numeric" autoComplete="off" aria-label="Parent PIN again" value={again} onChange={(e) => setAgain(cleanPinInput(e.target.value))} />
      )}
      {err && <p className="m-0 font-medium text-error" role="alert">{err}</p>}
      <Button type="submit" disabled={pin.length !== 4 || busy}>
        <Lock />
        {busy ? "Checking…" : first ? "Set PIN and open" : "Open"}
      </Button>
    </form>
  );
}
