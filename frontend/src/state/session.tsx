// Who is logged in (from GET /api/me) and the server status (from GET /health).
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, ApiError, type Health, type Me } from "@/lib/api";
import { isTheme, setTheme } from "@/lib/theme";

interface SessionValue {
  me: Me | null;
  /** True until the first /api/me answer (or failure). */
  loading: boolean;
  /** The auth endpoints answered 404: backend part not merged yet. */
  authMissing: boolean;
  refresh(): Promise<Me | null>;
  setMe(me: Me | null): void;
  logout(): Promise<void>;
  health: Health | null;
  healthError: boolean;
  refreshHealth(): Promise<void>;
  setDemoMode(on: boolean): Promise<void>;
  /** Missing provider keys, by name. Empty when all keys are set. */
  missingKeys: string[];
}

const SessionContext = createContext<SessionValue | null>(null);

/** The session when inside SessionProvider, else null (screens that also render standalone). */
export function useOptionalSession(): SessionValue | null {
  return useContext(SessionContext);
}

export function useSession(): SessionValue {
  const v = useContext(SessionContext);
  if (!v) throw new Error("useSession outside SessionProvider");
  return v;
}

const KEY_NAMES: Record<string, string> = { voice: "Voice", ai: "AI" };

export function SessionProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);
  const [authMissing, setAuthMissing] = useState(false);
  const [health, setHealth] = useState<Health | null>(null);
  const [healthError, setHealthError] = useState(false);

  const refresh = useCallback(async () => {
    try {
      const r = await api.session();
      const m = r.authenticated && r.profile ? r.profile : null;
      setMe(m);
      setAuthMissing(false);
      return m;
    } catch (err) {
      setMe(null);
      if (err instanceof ApiError && err.kind === "not_ready") setAuthMissing(true);
      return null;
    } finally {
      setLoading(false);
    }
  }, []);

  const refreshHealth = useCallback(async () => {
    try {
      setHealth(await api.health());
      setHealthError(false);
    } catch {
      setHealthError(true);
    }
  }, []);

  useEffect(() => {
    void refresh();
    void refreshHealth();
  }, [refresh, refreshHealth]);

  const logout = useCallback(async () => {
    try {
      await api.logout();
    } catch {
      /* the cookie may already be gone; the UI logs out either way */
    }
    setMe(null);
  }, []);

  const setDemoMode = useCallback(async (on: boolean) => {
    setHealth(await api.setDemoMode(on));
  }, []);

  // The signed-in student's own theme wins over whatever this browser showed before.
  useEffect(() => {
    if (me?.theme && isTheme(me.theme)) setTheme(me.theme);
  }, [me?.id, me?.theme]);

  const missingKeys = useMemo(
    () => (health ? Object.entries(health.keys).filter(([, v]) => !v).map(([k]) => KEY_NAMES[k] ?? k) : []),
    [health],
  );

  const value = useMemo<SessionValue>(
    () => ({ me, loading, authMissing, refresh, setMe, logout, health, healthError, refreshHealth, setDemoMode, missingKeys }),
    [me, loading, authMissing, refresh, logout, health, healthError, refreshHealth, setDemoMode, missingKeys],
  );
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}
