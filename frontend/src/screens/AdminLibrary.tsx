// Admin-only Library: books, ingest status, page and section counts, eval score, re-index.
// Separate admin login (kt_admin); not linked from the student app. There is NO upload control
// here or anywhere for students or parents: books are added by the admin on the server.
// Until the book pipeline's helpers exist the server answers an empty list with a note, and
// re-index answers 501; this screen says so instead of showing anything made up.
import { useEffect, useState, type FormEvent } from "react";
import { BookOpen, IndianRupee, Library, LogIn, LogOut, RefreshCw, ServerOff, ShieldCheck } from "lucide-react";
import { toast } from "sonner";
import { Brand, EmptyState, G, GradientTile } from "@/components/bits";
import { Button } from "@/components/ui/button";
import { cn } from "@/components/ui/utils";
import { Progress } from "@/components/ui/progress";
import { store } from "@/lib/hooks";
import { adminApi, ApiError, describeError, type AdminBook, type AdminMe, type AdminUsage } from "@/lib/api";

type Phase = "checking" | "login" | "ready" | "awaiting";

const STATUS_STYLE: Record<string, string> = {
  ready: "bg-primary-container text-on-primary-container",
  ingested: "bg-primary-container text-on-primary-container",
  failed: "bg-error-container text-on-error-container",
};

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0 rounded-2xl bg-surface-low px-3 py-2">
      <b className="block text-lg tabular-nums">{value}</b>
      <span className="text-xs text-ink-2">{label}</span>
    </div>
  );
}

const num = (n: number | null | undefined) => (typeof n === "number" ? n.toLocaleString("en-IN") : "—");

/** Server status: version, keys present (booleans only) and the demo switch. */
function StatusCard() {
  const [s, setS] = useState<{ version: string; demo_mode: boolean; keys: Record<string, boolean> } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    adminApi.status().then(setS).catch((e) => setErr(describeError(e).en));
  }, []);
  return (
    <section className="flex shrink-0 flex-col gap-3 rounded-[24px] border border-outline-variant bg-white p-4">
      <div className="flex items-center gap-3">
        <GradientTile icon={ShieldCheck} gradient={G.g1} />
        <div className="min-w-0 flex-1">
          <b className="block">Server</b>
          <span className="block text-sm text-ink-2">{s ? `Version ${s.version}` : err ?? "Checking…"}</span>
        </div>
      </div>
      {s && (
        <div className="flex flex-wrap items-center gap-2 text-[13px]">
          {Object.entries(s.keys).map(([k, v]) => (
            <span key={k} className={cn("rounded-full px-2.5 py-1 font-semibold", v ? "bg-primary-container text-on-primary-container" : "bg-amber-container text-on-amber-container")}>
              {k}: {v ? "key set" : "key not set"}
            </span>
          ))}
          <label className="ml-auto inline-flex min-h-11 items-center gap-2 font-semibold">
            Demo mode
            <input
              type="checkbox"
              className="size-5 accent-[#2e7d32]"
              checked={s.demo_mode}
              onChange={async (e) => {
                try {
                  const r = await adminApi.setDemoMode(e.target.checked);
                  setS({ ...s, demo_mode: r.demo_mode });
                } catch (er) {
                  toast.error(describeError(er).en);
                }
              }}
            />
          </label>
        </div>
      )}
    </section>
  );
}

/** Running Sarvam spend from GET /api/admin/usage. Honest empty state until it exists. */
function UsageCard() {
  const [u, setU] = useState<AdminUsage | null>(null);
  const [state, setState] = useState<"loading" | "ok" | "missing" | "error">("loading");
  useEffect(() => {
    adminApi
      .usage()
      .then((r) => {
        setU(r);
        setState(typeof r?.used_inr === "number" ? "ok" : "missing");
      })
      .catch((e) => setState(e instanceof ApiError && (e.kind === "not_ready" || e.kind === "not_found") ? "missing" : "error"));
  }, []);
  const inr = (n: number) => `₹${n.toLocaleString("en-IN", { maximumFractionDigits: 2 })}`;
  const pct = u && u.budget_inr ? Math.min(100, Math.round((u.used_inr / u.budget_inr) * 100)) : null;
  return (
    <section className="flex shrink-0 flex-col gap-3 rounded-[24px] border border-outline-variant bg-white p-4">
      <div className="flex items-center gap-3">
        <GradientTile icon={IndianRupee} gradient={G.g2} />
        <div className="min-w-0 flex-1">
          <b className="block">Sarvam spend</b>
          <span className="block text-sm text-ink-2">Speech-to-text, voice and language model use</span>
        </div>
      </div>
      {state === "loading" && <div className="h-10 animate-pulse rounded-2xl bg-surface-mid" />}
      {state === "missing" && <p className="m-0 text-sm text-ink-2">Usage tracking is not on this server yet. The running total shows here once it is.</p>}
      {state === "error" && <p className="m-0 text-sm text-ink-2">Could not load usage right now.</p>}
      {state === "ok" && u && (
        <>
          <p className="m-0 text-[22px] font-bold tabular-nums">
            {inr(u.used_inr)}
            {u.budget_inr ? <span className="text-base font-medium text-ink-2"> used of {inr(u.budget_inr)}</span> : null}
          </p>
          {pct !== null && <Progress value={pct} aria-label={`${pct}% of budget used`} />}
          <div className="grid grid-cols-3 gap-2">
            <Stat label="STT seconds" value={num(u.stt_seconds)} />
            <Stat label="TTS characters" value={num(u.tts_chars)} />
            <Stat label="LLM tokens" value={num(u.llm_tokens)} />
          </div>
        </>
      )}
    </section>
  );
}

export default function AdminLibrary() {
  const [phase, setPhase] = useState<Phase>("checking");
  const [admin, setAdmin] = useState<AdminMe | null>(null);
  const [books, setBooks] = useState<AdminBook[]>([]);
  const [note, setNote] = useState<string | null>(null);
  const [user, setUser] = useState("");
  const [pass, setPass] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const loadBooks = async () => {
    const r = await adminApi.books();
    setBooks(r.books);
    setNote(r.note);
    setPhase("ready");
  };

  const start = async () => {
    // Only ask the server when this browser signed in before, so a signed-out visit logs no 401.
    if (store.get("kt.adminSeen") !== "1") {
      setPhase("login");
      return;
    }
    try {
      setAdmin(await adminApi.me());
      await loadBooks();
    } catch (e) {
      if (e instanceof ApiError && e.kind === "not_ready") setPhase("awaiting");
      else {
        if (!(e instanceof ApiError && e.kind === "unauthorized")) setErr(describeError(e).en);
        setPhase("login");
      }
    }
  };
  useEffect(() => {
    void start();
  }, []);

  const login = async (e: FormEvent) => {
    e.preventDefault();
    setErr(null);
    setBusy("login");
    try {
      setAdmin(await adminApi.login(user.trim(), pass));
      store.set("kt.adminSeen", "1");
      setPass("");
      await loadBooks();
    } catch (e2) {
      setPass("");
      if (e2 instanceof ApiError && e2.kind === "not_ready") setPhase("awaiting");
      else if (e2 instanceof ApiError && e2.kind === "unauthorized") {
        const left = e2.attemptsLeft;
        setErr(`Wrong admin username or password.${left !== null ? ` ${left} ${left === 1 ? "try" : "tries"} left.` : ""}`);
      } else setErr(describeError(e2).en);
    } finally {
      setBusy(null);
    }
  };

  const reindex = async (b?: AdminBook) => {
    const key = b?.id ?? "all";
    setBusy(key);
    try {
      const r = await adminApi.reindex(b?.id);
      toast.success(b ? `Re-index started for ${b.title || b.id}` : "Re-index started for all books");
      if (b) setBooks((list) => list.map((x) => (x.id === b.id ? { ...x, status: r.status ?? "queued" } : x)));
    } catch (e) {
      toast.error(e instanceof ApiError && e.kind === "not_ready" ? "Re-index is not available on the server yet." : describeError(e).en);
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="min-h-dvh bg-surface">
      <header className="sticky top-0 z-20 border-b border-[rgba(194,201,189,.5)] bg-[rgba(247,251,242,.9)] backdrop-blur-md">
        <div className="gutter mx-auto flex h-16 max-w-[1000px] items-center gap-3 xl:max-w-none xl:px-10">
          <Brand className="min-w-0 flex-1" />
          <span className="inline-flex shrink-0 items-center gap-1.5 rounded-full bg-secondary px-3 py-1.5 text-[13px] font-semibold text-on-secondary-container">
            <ShieldCheck className="size-4" />
            {admin ? admin.username : "Admin"}
          </span>
          {phase === "ready" && (
            <Button
              variant="ghost"
              size="icon"
              aria-label="Log out"
              onClick={async () => {
                try {
                  await adminApi.logout();
                } catch {
                  /* ignore */
                }
                setAdmin(null);
                store.set("kt.adminSeen", "0");
                setPhase("login");
              }}
            >
              <LogOut />
            </Button>
          )}
        </div>
      </header>
      <main className="gutter mx-auto flex max-w-[1000px] flex-col gap-4 py-6 xl:max-w-none xl:px-10">
        <div className="flex shrink-0 flex-wrap items-end justify-between gap-3">
          <div className="min-w-0">
            <h1 className="text-2xl font-bold">Library</h1>
            <p className="m-0 mt-0.5 text-sm text-ink-2">Textbooks the app teaches from. Managed by the admin only.</p>
          </div>
          {phase === "ready" && books.length > 0 && (
            <Button variant="tonal" disabled={busy === "all"} onClick={() => reindex()}>
              <RefreshCw className={busy === "all" ? "animate-spin" : undefined} />
              Re-index all
            </Button>
          )}
        </div>

        {phase === "checking" && <div className="h-24 animate-pulse rounded-[24px] bg-surface-mid" />}

        {phase === "awaiting" && (
          <EmptyState icon={ServerOff} gradient={G.amber} title="Waiting for the admin backend">
            The admin endpoints are not on this server yet. This screen fills in by itself once they are.
          </EmptyState>
        )}

        {phase === "login" && (
          <form onSubmit={login} className="mx-auto flex w-full max-w-[420px] flex-col gap-3 rounded-[28px] border border-outline-variant bg-white p-5 shadow-soft">
            <h2 className="text-xl font-bold">Admin sign-in</h2>
            <p className="m-0 text-sm text-ink-2">Separate from student and parent logins. Admin accounts are created on the server only.</p>
            <input className="h-12 rounded-2xl border-[1.5px] border-outline px-4 outline-none focus:border-primary" placeholder="Admin username" autoComplete="username" value={user} onChange={(e) => setUser(e.target.value)} aria-label="Admin username" />
            <input className="h-12 rounded-2xl border-[1.5px] border-outline px-4 outline-none focus:border-primary" placeholder="Password" type="password" autoComplete="current-password" value={pass} onChange={(e) => setPass(e.target.value)} aria-label="Admin password" />
            {err && <p className="m-0 font-medium text-error" role="alert">{err}</p>}
            <Button type="submit" disabled={!user.trim() || !pass || busy === "login"}>
              <LogIn />
              Sign in
            </Button>
          </form>
        )}

        {phase === "ready" && <StatusCard />}
        {phase === "ready" && <UsageCard />}

        {phase === "ready" && books.length === 0 && (
          <EmptyState icon={note ? ServerOff : Library} gradient={note ? G.amber : G.g1} title={note ? "Book list is not connected yet" : "No books yet"}>
            {note ? `The server says: ${note}.` : "Books are added on the server by the admin (there is no upload here). Once a book is ingested, its status and counts show here."}
          </EmptyState>
        )}

        {phase === "ready" && books.length > 0 && (
          <ul className="m-0 grid list-none grid-cols-1 gap-3 p-0 lg:grid-cols-2 2xl:grid-cols-3">
            {books.map((b) => (
              <li key={b.id} className="flex min-w-0 flex-col gap-3 rounded-[24px] border border-outline-variant bg-white p-4">
                <div className="flex items-start gap-3">
                  <GradientTile icon={BookOpen} gradient={G.g1} />
                  <div className="min-w-0 flex-1">
                    <b className="block">{b.title || b.id}</b>
                    <span className="block text-sm text-ink-2">
                      {[b.class ? `Class ${b.class}` : null, b.subject, b.medium ? `${b.medium} medium` : null].filter(Boolean).join(" · ") || "No details"}
                    </span>
                  </div>
                  {b.status && <span className={cn("shrink-0 rounded-full px-2.5 py-1 text-xs font-semibold capitalize", STATUS_STYLE[b.status] ?? "bg-amber-container text-on-amber-container")}>{b.status}</span>}
                </div>
                <div className="grid grid-cols-3 gap-2">
                  <Stat label="pages" value={num(b.pages)} />
                  <Stat label="sections" value={num(b.sections)} />
                  <Stat label="eval score" value={typeof b.eval_score === "number" ? `${Math.round(b.eval_score * 100)}%` : "—"} />
                </div>
                {b.error && <p className="m-0 text-sm text-error">{b.error}</p>}
                <Button variant="tonal" className="self-start" disabled={busy === b.id} onClick={() => reindex(b)}>
                  <RefreshCw className={busy === b.id ? "animate-spin" : undefined} />
                  Re-index
                </Button>
              </li>
            ))}
          </ul>
        )}
      </main>
    </div>
  );
}
