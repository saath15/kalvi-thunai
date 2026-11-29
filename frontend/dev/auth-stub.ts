// DEV ONLY. In-memory stand-in for the auth-profiles API (docs/api-auth.md) so the sign-up and
// login flows can be built before that branch merges. Loaded only by `vite --mode stub`, runs
// inside the Vite dev server, never bundled into dist, never used against the real backend.
// Starts empty: no seeded students. Secrets are compared in memory and never logged.
import type { IncomingMessage, ServerResponse } from "node:http";
import { randomUUID } from "node:crypto";
import type { Plugin } from "vite";

interface Profile {
  id: string;
  display_name: string;
  avatar: string;
  class: number;
  credential_type: "password" | "pin";
  school: string;
  board: string;
  medium: string;
  talk_language: string;
  username: string;
  voice_speed: number;
  parent_consent: boolean;
  secret: string;
}

const profiles = new Map<string, Profile>();
const sessions = new Map<string, string>(); // session id -> profile id
const fails = new Map<string, { n: number; until: number }>();
let parentPin: string | null = null;
const audit: { ts: string; kind: string; subject: null; ip_hash: string; count: number }[] = [];

const pub = ({ secret: _s, ...p }: Profile) => ({ ...p, pin_allowed: p.class <= 7 });
const card = (p: Profile) => ({ id: p.id, display_name: p.display_name, avatar: p.avatar, class: p.class, credential_type: p.credential_type });

function send(res: ServerResponse, status: number, body: unknown, headers: Record<string, string> = {}) {
  res.writeHead(status, { "Content-Type": "application/json", ...headers });
  res.end(JSON.stringify(body));
}
const err = (res: ServerResponse, status: number, error: string, message: string, extra: Record<string, unknown> = {}, headers: Record<string, string> = {}) =>
  send(res, status, { error, message, message_ta: message, ...extra }, headers);

async function readJson(req: IncomingMessage): Promise<Record<string, unknown>> {
  const chunks: Buffer[] = [];
  for await (const c of req) chunks.push(c as Buffer);
  try {
    return chunks.length ? JSON.parse(Buffer.concat(chunks).toString("utf8")) : {};
  } catch {
    return {};
  }
}

function sessionOf(req: IncomingMessage): Profile | null {
  const m = /(?:^|;\s*)kt_session=([^;]+)/.exec(req.headers.cookie || "");
  const pid = m ? sessions.get(m[1]) : undefined;
  return pid ? profiles.get(pid) ?? null : null;
}
function login(res: ServerResponse, p: Profile, status: number) {
  const sid = randomUUID();
  sessions.set(sid, p.id);
  send(res, status, pub(p), { "Set-Cookie": `kt_session=${sid}; HttpOnly; SameSite=Lax; Path=/` });
}
function suggest(name: string): string[] {
  const base = name.toLowerCase().normalize("NFKD").replace(/[^a-z0-9]/g, "").slice(0, 14) || "student";
  const taken = new Set([...profiles.values()].map((p) => p.username));
  const out: string[] = [];
  for (const c of [base, `${base}${new Date().getFullYear() % 100}`, `${base}_1`, `${base}.k`, `${base}7`]) if (!taken.has(c) && c.length >= 3) out.push(c);
  return out.slice(0, 5);
}

export function authStub(): Plugin {
  return {
    name: "kt-dev-auth-stub",
    apply: "serve",
    configureServer(server) {
      server.config.logger.info("  [stub] /api auth endpoints are served by frontend/dev/auth-stub.ts (dev only)");
      server.middlewares.use(async (req, res, next) => {
        const url = new URL(req.url || "/", "http://x");
        const path = url.pathname;
        const method = req.method || "GET";
        if (!path.startsWith("/api/") || path === "/api/demo-mode" || path.startsWith("/api/admin")) return next();

        if (path === "/api/profiles" && method === "GET")
          return send(res, 200, { profiles: [...profiles.values()].map(card), family_has_parent_pin: parentPin !== null });
        if (path === "/api/family" && method === "GET") return send(res, 200, { has_parent_pin: parentPin !== null, profile_count: profiles.size });
        if (path === "/api/username-suggest") return send(res, 200, { suggestions: suggest(url.searchParams.get("name") || "") });

        if (path === "/api/profiles" && method === "POST") {
          const b = await readJson(req);
          if (b.board !== "TN_STATE_BOARD") return err(res, 422, "board_coming_soon", "Only TN State Board is available");
          if (b.parent_consent !== true) return err(res, 422, "consent_required", "Parent consent is required");
          const cls = Number(b.class);
          const type = b.credential_type === "pin" ? "pin" : "password";
          const secret = String(b.secret || "");
          if (type === "pin" && (cls > 7 || !/^\d{4}$/.test(secret))) return err(res, 422, "invalid_secret", "PIN must be 4 digits, class 6-7 only");
          if (type === "password" && secret.length < 6) return err(res, 422, "invalid_secret", "Password needs 6 characters");
          const username = String(b.username || "");
          if ([...profiles.values()].some((p) => p.username === username)) return err(res, 409, "username_taken", "Username taken", { suggestions: suggest(String(b.display_name || "")) });
          const pp = String(b.parent_pin || "");
          if (parentPin === null) parentPin = pp;
          else if (pp !== parentPin) return err(res, 403, "wrong_parent_pin", "Wrong parent PIN");
          const p: Profile = {
            id: randomUUID().slice(0, 8),
            display_name: String(b.display_name),
            avatar: String(b.avatar),
            class: cls,
            credential_type: type,
            school: String(b.school),
            board: "TN_STATE_BOARD",
            medium: String(b.medium),
            talk_language: String(b.talk_language),
            username,
            voice_speed: 1,
            parent_consent: true,
            secret,
          };
          profiles.set(p.id, p);
          return login(res, p, 201);
        }

        if (path === "/api/login" && method === "POST") {
          const b = await readJson(req);
          const p = [...profiles.values()].find((x) => x.id === String(b.profile_id) || x.username === b.username);
          if (!p) return err(res, 401, "wrong_secret", "Wrong password or PIN", { attempts_left: 4 });
          const f = fails.get(p.id) ?? { n: 0, until: 0 };
          if (f.until > Date.now()) {
            const s = Math.ceil((f.until - Date.now()) / 1000);
            return err(res, 429, "locked", "Too many tries", { retry_after: s }, { "Retry-After": String(s) });
          }
          if (b.secret !== p.secret) {
            f.n += 1;
            if (f.n >= 5) {
              f.n = 0;
              f.until = Date.now() + 60_000;
            }
            fails.set(p.id, f);
            return err(res, 401, "wrong_secret", "Wrong password or PIN", { attempts_left: Math.max(0, 5 - f.n) });
          }
          fails.delete(p.id);
          return login(res, p, 200);
        }
        if (path === "/api/logout") return send(res, 200, { ok: true }, { "Set-Cookie": "kt_session=; Max-Age=0; Path=/" });

        if (path === "/api/family/verify-pin" && method === "POST") {
          const b = await readJson(req);
          if (parentPin !== null && b.pin === parentPin) return send(res, 200, { ok: true, expires_in: 600 });
          audit.unshift({ ts: new Date().toISOString(), kind: "parent_pin_failed", subject: null, ip_hash: "0000dev0", count: 1 });
          return err(res, 403, "wrong_parent_pin", "Wrong parent PIN");
        }
        if (path === "/api/family/audit" && method === "GET") {
          return send(res, 200, { events: audit.slice(0, Number(url.searchParams.get("limit") || 50)) });
        }
        if (path === "/api/onboarding/parse") return err(res, 503, "key not set", "key not set");

        const me = sessionOf(req);
        if (!me) return err(res, 401, "not_logged_in", "Not logged in");
        if (path === "/api/me" && method === "GET") return send(res, 200, pub(me));
        if (path === "/api/me" && method === "PATCH") {
          const b = await readJson(req);
          for (const k of ["display_name", "avatar", "class", "school", "medium", "talk_language", "voice_speed"] as const) if (k in b) (me as unknown as Record<string, unknown>)[k] = b[k];
          return send(res, 200, pub(me));
        }
        if (path === "/api/me/credential" && method === "POST") {
          const b = await readJson(req);
          if (b.current_secret !== me.secret) return err(res, 401, "wrong_secret", "Wrong current secret");
          me.credential_type = b.credential_type === "pin" ? "pin" : "password";
          me.secret = String(b.secret);
          return send(res, 200, pub(me));
        }
        if (path === "/api/family/parent-pin" && method === "POST") {
          const b = await readJson(req);
          if (parentPin !== null && b.current_pin !== parentPin) return err(res, 403, "wrong_parent_pin", "Wrong parent PIN");
          parentPin = String(b.pin);
          return send(res, 200, { ok: true });
        }
        const del = /^\/api\/profiles\/([^/]+)$/.exec(path);
        if (del && method === "DELETE") {
          const b = await readJson(req);
          if (b.confirm !== true || b.parent_pin !== parentPin) return err(res, 403, "wrong_parent_pin", "Wrong parent PIN");
          profiles.delete(decodeURIComponent(del[1]));
          return send(res, 200, { ok: true });
        }
        return next();
      });
    },
  };
}
