// Settings with tabs and cards: profile, voice, password/PIN, and the parent area (parent PIN).
import { useEffect, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { Eye, KeyRound, Lock, Save, ShieldCheck, Trash2, UserRound, Volume2 } from "lucide-react";
import { toast } from "sonner";
import { AvatarTile } from "@/components/bits";
import { AuditCard } from "@/components/AuditCard";
import { BottomSheet } from "@/components/BottomSheet";
import { ParentGate } from "@/components/ParentGate";
import { ThemeSwitch } from "@/components/ThemeSwitch";
import { Button } from "@/components/ui/button";
import { Slider } from "@/components/ui/slider";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { cn } from "@/components/ui/utils";
import { api, ApiError, describeError, type CredentialType, type Me, type Medium } from "@/lib/api";
import { TALK_LANGUAGES } from "@/lib/languages";
import { AVATARS } from "@/lib/avatars";
import { cleanPinInput, pinAllowed } from "@/lib/signup";
import { useSession } from "@/state/session";
import { useVoiceState } from "@/state/voice";
import { Link } from "react-router-dom";
import { pagesApi } from "@/lib/pages";
import { store } from "@/lib/hooks";
import { friendlyError } from "@/lib/errors";

function Card({ title, children }: { title?: string; children: ReactNode }) {
  return (
    <section className="flex shrink-0 flex-col overflow-hidden rounded-[24px] border border-outline-variant bg-white">
      {title && <h2 className="px-4 pb-1 pt-4 text-[15px] font-bold text-ink-2">{title}</h2>}
      {children}
    </section>
  );
}

function Row({ label, sub, children, stack }: { label: string; sub?: string; children?: ReactNode; stack?: boolean }) {
  return (
    <div className={cn("flex gap-3.5 border-b border-surface-high px-4 py-3.5 last:border-b-0", stack ? "flex-col" : "flex-wrap items-center")}>
      <div className="min-w-0 flex-1">
        <b className="block text-[15px] font-semibold">{label}</b>
        {sub && <span className="block text-[13px] text-ink-2">{sub}</span>}
      </div>
      {children}
    </div>
  );
}

function Seg<T extends string | number>({ value, options, onChange, label }: { value: T | undefined; options: [T, string][]; onChange: (v: T) => void; label: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="flex max-w-full flex-wrap gap-1 rounded-full bg-surface-mid p-1">
      {options.map(([v, l]) => (
        <button key={String(v)} type="button" role="radio" aria-checked={value === v} onClick={() => onChange(v)} className={cn("min-h-10 rounded-full px-3.5 text-[13px] font-semibold", value === v ? "bg-white text-primary shadow-sm" : "text-ink-2")}>
          {l}
        </button>
      ))}
    </div>
  );
}

const Input = (p: React.InputHTMLAttributes<HTMLInputElement>) => (
  <input {...p} className={cn("h-12 w-full min-w-0 rounded-2xl border-[1.5px] border-outline bg-white px-4 text-base outline-none focus:border-primary", p.className)} />
);

function ProfileTab({ me }: { me: Me }) {
  const { setMe } = useSession();
  const [form, setForm] = useState<Partial<Me>>({});
  const [busy, setBusy] = useState(false);
  const v = { ...me, ...form };
  const dirty = Object.keys(form).length > 0;
  const save = async () => {
    if (!v.display_name?.trim()) return toast("The name cannot be empty.");
    setBusy(true);
    try {
      const body: Partial<Me> = { ...form };
      if (body.display_name) body.display_name = body.display_name.trim();
      if (body.school !== undefined) body.school = body.school.trim() || undefined; // optional
      setMe(await api.updateMe(body));
      setForm({});
      toast.success("Saved");
    } catch (err) {
      toast.error(describeError(err).en);
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <Card>
        <Row label="Name" stack>
          <Input value={v.display_name ?? ""} maxLength={40} onChange={(e) => setForm({ ...form, display_name: e.target.value })} aria-label="Name" />
        </Row>
        <Row label="Class" sub="Moved up a class? Change it here." stack>
          <Seg label="Class" value={v.class} options={[6, 7, 8, 9, 10].map((c) => [c, `Class ${c}`] as [number, string])} onChange={(c) => setForm({ ...form, class: c })} />
          {me.credential_type === "pin" && ((v.class && !pinAllowed(v.class)) || me.pin_allowed === false) && <p className="m-0 text-sm text-on-amber-container">Your PIN keeps working. From Class 8 a password is safer: you can set one in the Password tab.</p>}
        </Row>
        <Row label="Study friend's name" sub="What you call your study friend. Leave it empty for Thunai." stack>
          <Input value={v.assistant_name ?? ""} maxLength={20} placeholder="Thunai" onChange={(e) => setForm({ ...form, assistant_name: e.target.value })} aria-label="Study friend's name" />
        </Row>
        <Row label="School" sub="Optional" stack>
          <Input value={v.school ?? ""} maxLength={80} onChange={(e) => setForm({ ...form, school: e.target.value })} aria-label="School" />
        </Row>
        <Row label="Book medium" sub="Tamil Nadu state board books come in English medium and Tamil medium." stack>
          <Seg<Medium> label="Book medium" value={v.medium} options={[["english", "English medium"], ["tamil", "Tamil medium"]]} onChange={(m) => setForm({ ...form, medium: m })} />
        </Row>
        <Row label="Talk and display language" sub="How Kalvi Thunai talks to you and the language of the screens." stack>
          <div role="radiogroup" aria-label="Talk and display language" className="grid w-full grid-cols-1 gap-1.5 sm:grid-cols-2">
            {TALK_LANGUAGES.map((l) => (
              <button key={l.id} type="button" role="radio" aria-checked={(v.talk_language ?? "tanglish") === l.id} onClick={() => setForm({ ...form, talk_language: l.id })} className={cn("flex min-h-12 flex-col items-start rounded-2xl border-[1.5px] px-3.5 py-2 text-left", (v.talk_language ?? "tanglish") === l.id ? "border-primary bg-primary-container" : "border-outline-variant bg-white")}>
                <span className="text-[14px] font-semibold">
                  {l.name}
                  {l.native && <span className={cn("ml-2 font-normal", l.nativeTamil && "ta")} lang={l.nativeTamil ? "ta" : undefined} data-bilingual-term="">{l.native}</span>}
                </span>
                <span className="text-[12px] text-ink-2">{l.sub}</span>
              </button>
            ))}
          </div>
        </Row>
        <Row label="Avatar" stack>
          <div className="grid grid-cols-6 gap-2">
            {AVATARS.map((a) => (
              <button key={a.id} type="button" aria-label={a.label} aria-pressed={v.avatar === a.id} onClick={() => setForm({ ...form, avatar: a.id })} className={cn("grid aspect-square min-w-0 place-items-center rounded-2xl border-[3px] p-0.5", v.avatar === a.id ? "border-primary" : "border-transparent")}>
                <AvatarTile avatar={a.id} size={44} radius={14} className="max-w-full" />
              </button>
            ))}
          </div>
        </Row>
      </Card>
      <Button onClick={save} disabled={!dirty || busy} className="self-start">
        <Save />
        {busy ? "Saving…" : "Save changes"}
      </Button>
    </>
  );
}

function VoiceTab({ me }: { me: Me }) {
  const { setMe, health, missingKeys } = useSession();
  const [speed, setSpeed] = useState(me.voice_speed ?? 1);
  useEffect(() => setSpeed(me.voice_speed ?? 1), [me.voice_speed]);
  const commit = async (s: number) => {
    try {
      setMe(await api.updateMe({ voice_speed: s }));
    } catch (err) {
      toast.error(describeError(err).en);
    }
  };
  const voice = useVoiceState();
  const [hearing, setHearing] = useState(false);
  const preview = async () => {
    // the chosen voice saying hello; a server without that recording plays its saved greeting
    setHearing(true);
    try {
      const r = health?.voice_choice && voice.playRecorded ? await fetch(`/api/clips/hello?voice=${me.voice_name ?? "Charon"}`, { credentials: "same-origin" }) : null;
      if (r?.ok && r.status !== 204) await voice.playRecorded?.(await r.arrayBuffer());
      else voice.say?.("greeting");
    } catch {
      voice.say?.("greeting");
    } finally {
      setHearing(false);
    }
  };
  const savePref = async (patch: Partial<Me>, label: string) => {
    try {
      const next = await api.updateMe(patch);
      setMe(next);
      const key = Object.keys(patch)[0] as keyof Me;
      if (next[key] === undefined) toast(friendlyError("generic"));
      else toast.success(`${label} saved`);
    } catch (err) {
      toast.error(describeError(err).en);
    }
  };
  return (
    <>
      <Card title={`How ${me.assistant_name || "Thunai"} talks`}>
        <Row label="Talk style" sub="Friend is relaxed and chatty; Teacher is step by step" stack>
          <Seg<"friend" | "teacher"> label="Talk style" value={me.talk_style ?? "friend"} options={[["friend", "Friend"], ["teacher", "Teacher"]]} onChange={(v) => savePref({ talk_style: v }, "Talk style")} />
        </Row>
        <Row label="Language lock" sub="Auto follows what you speak. Lock it to always hear Tamil or English." stack>
          <Seg<"auto" | "tamil" | "english"> label="Start language" value={me.start_language ?? "auto"} options={[["auto", "Auto"], ["tamil", "Tamil only"], ["english", "English only"]]} onChange={(v) => savePref({ start_language: v }, "Language lock")} />
        </Row>
        {health?.voice_choice && (
          <Row label="Voice" sub="Used from your next talk" stack>
            <Seg<"Charon" | "Aoede"> label="Voice" value={me.voice_name ?? "Charon"} options={[["Charon", "Anna"], ["Aoede", "Akka"]]} onChange={(v) => savePref({ voice_name: v }, "Voice")} />
          </Row>
        )}
        <Row label="Hear the voice" sub={voice.keyNotSet ? "Voice is off on this server" : "Plays a short greeting"}>
          <Button variant="tonal" disabled={hearing || !voice.say || voice.keyNotSet} onClick={preview}><Volume2 />Preview</Button>
        </Row>
      </Card>
      <Card>
        <Row label="Voice speed" sub={`${speed.toFixed(2)}x · slower helps with new topics`} stack>
          <Slider min={0.75} max={1.25} step={0.05} value={[speed]} onValueChange={([s]) => setSpeed(s)} onValueCommit={([s]) => commit(s)} aria-label="Voice speed" />
        </Row>
      </Card>
      <Card title="Server">
        <Row label="Provider keys" sub={missingKeys.length ? `Key not set: ${missingKeys.join(", ")}` : health ? "All keys are set" : "Checking…"} />
        <Row label="Demo mode" sub="Replays recorded audio instead of calling providers. Only the administrator can change it.">
          <Switch checked={!!health?.demo_mode} disabled aria-label="Demo mode" />
        </Row>
      </Card>
    </>
  );
}

function SecurityTab({ me }: { me: Me }) {
  const { setMe } = useSession();
  const canPin = pinAllowed(me.class);
  const [type, setType] = useState<CredentialType>(me.credential_type === "pin" && canPin ? "pin" : "password");
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [busy, setBusy] = useState(false);
  const valid = current.length > 0 && (type === "pin" ? /^\d{4}$/.test(next) : next.length >= 6);
  const save = async () => {
    setBusy(true);
    try {
      setMe(await api.changeCredential(current, type, next));
      setCurrent("");
      setNext("");
      toast.success(type === "pin" ? "PIN changed" : "Password changed");
    } catch (err) {
      toast.error(err instanceof ApiError && err.kind === "unauthorized" ? "The current password or PIN is not right." : describeError(err).en);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Card>
      <Row label={me.credential_type === "pin" ? "Current PIN" : "Current password"} stack>
        <Input type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} aria-label="Current password or PIN" />
      </Row>
      {canPin && (
        <Row label="New sign-in type" stack>
          <Seg<CredentialType> label="Sign-in type" value={type} options={[["password", "Password"], ["pin", "4-number PIN"]]} onChange={(t) => { setType(t); setNext(""); }} />
        </Row>
      )}
      <Row label={type === "pin" ? "New PIN (4 numbers)" : "New password (6 or more)"} stack>
        <Input type="password" autoComplete="new-password" inputMode={type === "pin" ? "numeric" : "text"} value={next} onChange={(e) => setNext(type === "pin" ? cleanPinInput(e.target.value) : e.target.value)} aria-label="New password or PIN" />
        <Button onClick={save} disabled={!valid || busy} className="self-start">
          <KeyRound />
          {busy ? "Saving…" : "Change"}
        </Button>
      </Row>
    </Card>
  );
}

function ParentTab({ me }: { me: Me }) {
  const nav = useNavigate();
  const { setMe } = useSession();
  const [cur, setCur] = useState("");
  const [pin, setPin] = useState("");
  const [delPin, setDelPin] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const changePin = async () => {
    setBusy(true);
    try {
      await api.setParentPin(pin, cur);
      setCur("");
      setPin("");
      toast.success("Parent PIN changed");
    } catch (err) {
      toast.error(err instanceof ApiError && err.kind === "forbidden" ? "The current parent PIN is not right." : describeError(err).en);
    } finally {
      setBusy(false);
    }
  };
  const del = async () => {
    setBusy(true);
    try {
      await api.deleteProfile(me.id, delPin);
      setConfirm(false);
      setMe(null);
      toast.success(`${me.display_name}'s profile was deleted`);
      nav("/profiles", { replace: true });
    } catch (err) {
      toast.error(err instanceof ApiError && err.kind === "forbidden" ? "The parent PIN is not right." : describeError(err).en);
    } finally {
      setBusy(false);
    }
  };
  return (
    <ParentGate what="the parent area">
      <Card title="Parent PIN">
        <Row label="Current parent PIN" stack>
          <Input type="password" inputMode="numeric" value={cur} onChange={(e) => setCur(cleanPinInput(e.target.value))} aria-label="Current parent PIN" />
        </Row>
        <Row label="New parent PIN" stack>
          <Input type="password" inputMode="numeric" value={pin} onChange={(e) => setPin(cleanPinInput(e.target.value))} aria-label="New parent PIN" />
          <Button onClick={changePin} disabled={cur.length !== 4 || pin.length !== 4 || busy} className="self-start">
            <Lock />
            Change parent PIN
          </Button>
        </Row>
      </Card>
      <Card title="Reports">
        <Row label="Reports" sub="See what was practised, and print it.">
          <Button asChild variant="tonal"><Link to="/app/reports">Open</Link></Button>
        </Row>
      </Card>
      <AuditCard />
      <Card title="Delete profile">
        <Row label={`Delete ${me.display_name}'s profile`} sub="Removes the profile, its transcripts and reports. This cannot be undone." stack>
          <Input type="password" inputMode="numeric" placeholder="Parent PIN" value={delPin} onChange={(e) => setDelPin(cleanPinInput(e.target.value))} aria-label="Parent PIN to delete" />
          <Button variant="destructive" className="self-start" disabled={delPin.length !== 4} onClick={() => setConfirm(true)}>
            <Trash2 />
            Delete profile
          </Button>
        </Row>
      </Card>
      <BottomSheet open={confirm} onOpenChange={setConfirm} title={`Delete ${me.display_name}?`} description="This cannot be undone.">
        <div className="flex flex-col gap-3">
          <p className="m-0 text-ink-2">The profile, its transcripts and its reports will be removed from this family.</p>
          <div className="flex flex-wrap gap-2">
            <Button variant="destructive" onClick={del} disabled={busy}>
              <Trash2 />
              {busy ? "Deleting…" : "Yes, delete"}
            </Button>
            <Button variant="outline" onClick={() => setConfirm(false)}>
              Keep it
            </Button>
          </div>
        </div>
      </BottomSheet>
    </ParentGate>
  );
}

/** Captions and text size are per-device conveniences (kept in this browser only). */
export function applyLook() {
  const size = store.get("kt.textSize") ?? "normal";
  document.documentElement.dataset.textSize = size;
}

function LookTab() {
  const [size, setSize] = useState(store.get("kt.textSize") ?? "normal");
  const [captions, setCaptions] = useState(store.get("kt.captions") !== "off");
  return (
    <Card title="Captions and appearance">
      <Row label="Live captions" sub="Show the words as they are spoken">
        <Switch checked={captions} onCheckedChange={(v) => { setCaptions(v); store.set("kt.captions", v ? "on" : "off"); }} aria-label="Live captions" />
      </Row>
      <Row label="Text size" sub="Bigger letters for reading" stack>
        <Seg<string> label="Text size" value={size} options={[["normal", "Normal"], ["large", "Large"], ["larger", "Larger"]]} onChange={(v) => { setSize(v); store.set("kt.textSize", v); applyLook(); }} />
      </Row>
      <Row label="Appearance" sub="Light, dark, or follow this device" stack>
        <ThemeSwitch labels />
      </Row>
    </Card>
  );
}

function PrivacyTab() {
  const [confirm, setConfirm] = useState(false);
  return (
    <>
      <Card title="What Thunai stores">
        <div className="flex flex-col gap-2 px-4 pb-4 text-[15px] text-ink-2">
          <p className="m-0">Only text: what you said and what Thunai said, a one-line summary of each session, and which ideas you explained. Your voice recording is never stored.</p>
          <p className="m-0">Phone numbers, emails and links are removed before anything is saved. Sessions older than 12 months are deleted.</p>
          <div className="flex flex-wrap gap-2">
            <Button asChild variant="tonal"><Link to="/app/history">View history</Link></Button>
            <Button variant="outline" onClick={() => setConfirm(true)}><Trash2 />Delete all history</Button>
          </div>
        </div>
      </Card>
      <Card title="What can Thunai do">
        <div className="flex flex-col gap-2 px-4 pb-4 text-[15px] text-ink-2">
          <p className="m-0">Talk about any topic in your books, listen while you teach it back, answer doubts with the page, and plan revisions.</p>
          <Button asChild variant="ghost" className="self-start"><Link to="/app/help">Things you can say</Link></Button>
        </div>
      </Card>
      <BottomSheet open={confirm} onOpenChange={setConfirm} title="Delete all history?" description="Every saved session is deleted. This cannot be undone.">
        <div className="flex flex-wrap gap-2">
          <Button variant="destructive" onClick={async () => { try { const r = await pagesApi.clearHistory(); toast.success(`${r.deleted} sessions deleted`); setConfirm(false); } catch (e) { toast.error(describeError(e).en); } }}><Trash2 />Yes, delete</Button>
          <Button variant="outline" onClick={() => setConfirm(false)}>Keep it</Button>
        </div>
      </BottomSheet>
    </>
  );
}

const TRIG = "min-w-0 flex-col gap-0.5 rounded-[20px] px-1 text-xs sm:flex-row sm:gap-1.5 sm:text-sm";

export default function Settings() {
  const { me } = useSession();
  if (!me) return null;
  return (
    <>
      <div className="shrink-0">
        <h1 className="text-2xl font-bold">Settings</h1>
        <p className="m-0 mt-0.5 text-sm text-ink-2">{me.display_name}'s profile</p>
      </div>
      <Tabs defaultValue="profile" className="gap-4">
        <TabsList aria-label="Settings sections" className="grid grid-cols-3 rounded-[24px] sm:grid-cols-6">
          <TabsTrigger value="profile" className={TRIG}><UserRound />Profile</TabsTrigger>
          <TabsTrigger value="voice" className={TRIG}><Volume2 />Voice</TabsTrigger>
          <TabsTrigger value="security" className={TRIG}><KeyRound />Password</TabsTrigger>
          <TabsTrigger value="parent" className={TRIG}><Lock />Parent</TabsTrigger>
          <TabsTrigger value="look" className={TRIG}><Eye />Look</TabsTrigger>
          <TabsTrigger value="privacy" className={TRIG}><ShieldCheck />Privacy</TabsTrigger>
        </TabsList>
        <TabsContent value="profile" className="flex flex-col gap-4"><ProfileTab me={me} /></TabsContent>
        <TabsContent value="voice" className="flex flex-col gap-4"><VoiceTab me={me} /></TabsContent>
        <TabsContent value="security" className="flex flex-col gap-4"><SecurityTab me={me} /></TabsContent>
        <TabsContent value="parent" className="flex flex-col gap-4"><ParentTab me={me} /></TabsContent>
        <TabsContent value="look" className="flex flex-col gap-4"><LookTab /></TabsContent>
        <TabsContent value="privacy" className="flex flex-col gap-4"><PrivacyTab /></TabsContent>
      </Tabs>
    </>
  );
}
