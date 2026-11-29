// "Who's studying?" Netflix-style picker from GET /api/profiles, plus "+ Add student".
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { motion, useReducedMotion } from "motion/react";
import { KeyRound, RefreshCw, Sparkles, UserPlus } from "lucide-react";
import { AvatarTile, Brand } from "@/components/bits";
import { Button } from "@/components/ui/button";
import { api, describeError, type ProfileCard, type ProfilesResponse } from "@/lib/api";
import { evaluationApi, useEvaluation } from "@/lib/evaluation";
import { useSession } from "@/state/session";

export default function Profiles() {
  const nav = useNavigate();
  const { me, setMe } = useSession();
  const evaluation = useEvaluation();
  const [demoPin, setDemoPin] = useState<string | null>(null);
  const [demoBusy, setDemoBusy] = useState(false);

  const tryDemo = async () => {
    setDemoBusy(true);
    setError(null);
    try {
      const made = await evaluationApi.demoFamily();
      setDemoPin(made.parent_pin);
      await load();
    } catch (err) {
      setError(describeError(err).en);
    } finally {
      setDemoBusy(false);
    }
  };

  const open = async (p: ProfileCard) => {
    if (me && String(me.id) === String(p.id)) return nav("/app/home");
    if (p.sample) {
      // fictional demo student: one tap, no password
      try {
        setMe(await evaluationApi.demoLogin(p.id));
        nav("/app/home");
      } catch (err) {
        setError(describeError(err).en);
      }
      return;
    }
    nav(`/login/${encodeURIComponent(String(p.id))}`, { state: { profile: p } });
  };
  const reduce = useReducedMotion();
  const [data, setData] = useState<ProfilesResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setError(null);
    try {
      setData(await api.profiles());
    } catch (err) {
      setError(describeError(err).en);
    }
  };
  useEffect(() => {
    void load();
  }, []);

  const profiles = data?.profiles ?? [];
  return (
    <div className="min-h-dvh bg-surface">
      <div className="gutter mx-auto flex min-h-dvh max-w-[760px] flex-col items-center justify-center gap-6 py-12 text-center lg:max-w-[1080px] lg:gap-10">
        <Brand />
        <div className="flex flex-col gap-1">
          <h1 className="text-[28px] font-bold lg:text-[40px]">Who's studying today?</h1>
          <p className="ta m-0 text-lg text-primary" lang="ta">
            இன்னைக்கு யார் படிக்கிறாங்க?
          </p>
          <p className="m-0 text-ink-2">Tap your name to start.</p>
        </div>

        {error && (
          <div role="alert" className="flex w-full flex-col items-center gap-3 rounded-[24px] bg-error-container px-4 py-4 text-on-error-container">
            <p className="m-0">Could not load the students: {error}</p>
            <Button variant="outline" onClick={load}>
              <RefreshCw />
              Try again
            </Button>
          </div>
        )}

        <ul className="m-0 grid w-full list-none grid-cols-2 gap-4 p-0 sm:grid-cols-[repeat(auto-fit,minmax(160px,1fr))]">
          {profiles.map((p, k) => (
            <motion.li key={p.id} initial={reduce ? false : { opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} transition={{ delay: k * 0.05, duration: 0.3 }} className="min-w-0">
              <button
                type="button"
                onClick={() => void open(p)}
                className="flex w-full flex-col items-center gap-2.5 rounded-[28px] border border-outline-variant bg-white px-3 py-5 shadow-soft lg:gap-3.5 lg:py-9 transition-[transform,box-shadow] duration-200 ease-m3 hover:-translate-y-0.5 hover:shadow-lift"
              >
                <AvatarTile avatar={p.avatar} name={p.display_name} size={76} radius={24} />
                <b className="block max-w-full truncate text-[17px]">{p.display_name}</b>
                <span className="text-[13px] text-ink-2">
                  Class {p.class} · {p.sample ? "Sample data" : p.credential_type === "pin" ? "PIN" : "Password"}
                </span>
              </button>
            </motion.li>
          ))}
          <li className="min-w-0">
            <button type="button" onClick={() => nav("/signup")} className="flex h-full w-full flex-col items-center gap-2.5 rounded-[28px] border-[1.5px] border-dashed border-[#9ccf98] bg-white px-3 py-5 lg:gap-3.5 lg:py-9 shadow-soft hover:-translate-y-0.5">
              <span className="grid size-[76px] place-items-center rounded-[24px] bg-surface-mid text-primary">
                <UserPlus className="size-8" />
              </span>
              <b className="text-[17px]">Add student</b>
              <span className="text-[13px] text-ink-2">{evaluation?.enabled ? "Create a test student profile" : "New profile"}</span>
            </button>
          </li>
        </ul>

        {data && profiles.length === 0 && (
          <p className="m-0 text-ink-2">
            {data.family_has_parent_pin
              ? "Already have a profile on another device? Sign in with your username below."
              : "No students yet. Add the first one: it takes about two minutes."}
          </p>
        )}

        {evaluation?.enabled && (
          <div className="flex w-full flex-col items-center gap-2 rounded-[24px] border border-outline-variant bg-white px-4 py-4">
            <Button onClick={tryDemo} disabled={demoBusy}>
              <Sparkles />
              {demoBusy ? "Making the demo family…" : "Try the demo family"}
            </Button>
            <p className="m-0 text-sm text-ink-2">Kavya (Class 9) and Arun (Class 6) are fictional students with sample data. Tap either to sign in.</p>
            {demoPin && <p className="m-0 text-sm font-semibold">Demo parent PIN: {demoPin}</p>}
          </div>
        )}

        <div className="flex flex-wrap items-center justify-center gap-3">
          <Button variant="outline" onClick={() => nav("/signin")}>
            <KeyRound />
            Sign in with your username
          </Button>
          <Button variant="ghost" onClick={() => nav("/signin?as=parent")}>
            Parent sign-in
          </Button>
        </div>
      </div>
    </div>
  );
}
