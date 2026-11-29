// "Sign-in attempts": failed parent-PIN and admin-login attempts, for the parent to see.
// Calm wording, relative times, an honest empty state. Never shows or asks for a secret.
import { useEffect, useState } from "react";
import { KeyRound, Lock, RefreshCw, ShieldCheck } from "lucide-react";
import { api, describeError, type AuditEvent } from "@/lib/api";
import { useT } from "@/i18n";

const LABELS: Record<string, { en: string; ta: string; tone: "calm" | "ok" | "note" }> = {
  parent_pin_failed: { en: "Parent PIN typed wrong", ta: "பெற்றோர் PIN தவறாக உள்ளிடப்பட்டது", tone: "note" },
  parent_pin_locked: { en: "Parent PIN paused for a short while", ta: "பெற்றோர் PIN சிறிது நேரம் நிறுத்தப்பட்டது", tone: "note" },
  parent_pin_ok: { en: "Parent PIN used", ta: "பெற்றோர் PIN பயன்படுத்தப்பட்டது", tone: "ok" },
  admin_login_failed: { en: "Admin sign-in did not work", ta: "நிர்வாகி நுழைவு தோல்வி", tone: "note" },
  admin_login_locked: { en: "Admin sign-in paused for a short while", ta: "நிர்வாகி நுழைவு சிறிது நேரம் நிறுத்தப்பட்டது", tone: "note" },
  admin_login_ok: { en: "Admin signed in", ta: "நிர்வாகி நுழைந்தார்", tone: "ok" },
};

/** "just now", "5 minutes ago", "yesterday", or a date. Exported for tests. */
export function relativeTime(iso: string, now = Date.now()): string {
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return "";
  const s = Math.max(0, Math.round((now - t) / 1000));
  if (s < 60) return "just now";
  const m = Math.round(s / 60);
  if (m < 60) return `${m} minute${m === 1 ? "" : "s"} ago`;
  const h = Math.round(m / 60);
  if (h < 24) return `${h} hour${h === 1 ? "" : "s"} ago`;
  const d = Math.round(h / 24);
  if (d === 1) return "yesterday";
  if (d < 7) return `${d} days ago`;
  return new Date(t).toLocaleDateString(undefined, { day: "numeric", month: "short" });
}

export function AuditCard() {
  const { d } = useT();
  const [events, setEvents] = useState<AuditEvent[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const load = async () => {
    setErr(null);
    try {
      setEvents(await api.familyAudit(50));
    } catch (e) {
      setErr(describeError(e).en);
    }
  };
  useEffect(() => {
    void load();
  }, []);
  const shown = (events ?? []).filter((e) => !e.kind.endsWith("_ok"));
  return (
    <section className="flex shrink-0 flex-col overflow-hidden rounded-[24px] border border-outline-variant bg-white">
      <div className="flex items-center gap-2 px-4 pb-1 pt-4">
        <h2 className="min-w-0 flex-1 text-[15px] font-bold text-ink-2">Sign-in attempts</h2>
        <button type="button" onClick={load} className="grid size-12 place-items-center rounded-full text-ink-2 hover:bg-surface-mid" aria-label="Refresh">
          <RefreshCw className="size-5" />
        </button>
      </div>
      <p className="m-0 px-4 pb-2 text-[13px] text-ink-2">Wrong parent PIN and admin sign-in tries on this device. Small slips are normal.</p>
      {err && <p className="m-0 px-4 pb-4 text-sm text-ink-2">{err}</p>}
      {events === null && !err && <div className="mx-4 mb-4 h-12 animate-pulse rounded-2xl bg-surface-mid" />}
      {events && shown.length === 0 && (
        <div className="flex items-center gap-3 px-4 pb-4">
          <span className="grid size-11 shrink-0 place-items-center rounded-2xl bg-primary-container text-on-primary-container">
            <ShieldCheck className="size-5" />
          </span>
          <span>
            <b className="block">No failed attempts</b>
            {d === "ta" && <span className="ta block text-[15px] text-ink-2" lang="ta">தவறான முயற்சிகள் எதுவும் இல்லை</span>}
          </span>
        </div>
      )}
      {shown.length > 0 && (
        <ul className="m-0 list-none p-0">
          {shown.map((e, k) => {
            const l = LABELS[e.kind] ?? { en: e.kind.replace(/_/g, " "), ta: "", tone: "note" as const };
            const Icon = e.kind.startsWith("admin") ? KeyRound : Lock;
            return (
              <li key={`${e.ts}-${k}`} className="flex items-start gap-3 border-t border-surface-high px-4 py-3">
                <span className="grid size-10 shrink-0 place-items-center rounded-2xl bg-surface-mid text-ink-2">
                  <Icon className="size-5" />
                </span>
                <span className="min-w-0 flex-1">
                  <b className="block text-[15px] font-semibold">
                    {l.en}
                    {e.count && e.count > 1 ? ` · ${e.count} times` : ""}
                  </b>
                  {d === "ta" && l.ta && <span className="ta block text-[14px] text-ink-2" lang="ta">{l.ta}</span>}
                  <span className="block text-[13px] text-ink-2">
                    {relativeTime(e.ts)}
                    {e.subject ? ` · ${e.subject}` : ""}
                    {e.ip_hash ? ` · device ${e.ip_hash}` : ""}
                  </span>
                </span>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
