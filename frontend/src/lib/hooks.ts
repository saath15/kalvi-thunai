import { useEffect, useRef, useState } from "react";
import { describeError } from "./api";
import { useDataVersion } from "./dataBus";
import { isMissing, type Load } from "./pages";

export function useMediaQuery(query: string): boolean {
  const get = () => (typeof window !== "undefined" && window.matchMedia ? window.matchMedia(query).matches : false);
  const [match, setMatch] = useState(get);
  useEffect(() => {
    if (!window.matchMedia) return;
    const m = window.matchMedia(query);
    const on = () => setMatch(m.matches);
    on();
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, [query]);
  return match;
}

export const useIsTablet = () => useMediaQuery("(min-width: 768px)");
export const useIsLaptop = () => useMediaQuery("(min-width: 1200px)");

/** Safe localStorage (private windows can throw). */
export const store = {
  get(key: string): string | null {
    try {
      return localStorage.getItem(key);
    } catch {
      return null;
    }
  },
  set(key: string, value: string) {
    try {
      localStorage.setItem(key, value);
    } catch {
      /* ignore */
    }
  },
};

/** Loads once (and on `reload()`): loading, ok, missing (route not built yet) or error. When data
 *  changes elsewhere (lib/dataBus) it refetches quietly, keeping what is on screen; `live: false`
 *  for things that must not change under the student's hands (a quiz). */
export function useLoad<T>(fn: () => Promise<T>, deps: unknown[] = [], { live: follows = true }: { live?: boolean } = {}) {
  const [state, setState] = useState<Load<T>>({ state: "loading" });
  const [tick, setTick] = useState(0);
  const version = useDataVersion();
  const seen = useRef(version);
  useEffect(() => {
    if (version === seen.current) return;
    seen.current = version;
    if (!follows) return;
    let live = true;
    fn()
      .then((data) => live && setState({ state: "ok", data }))
      .catch(() => undefined); // the next visit loads it again
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [version]);
  useEffect(() => {
    let live = true;
    setState({ state: "loading" });
    fn()
      .then((data) => live && setState({ state: "ok", data }))
      .catch((err) => {
        if (!live) return;
        setState(isMissing(err) ? { state: "missing" } : { state: "error", message: describeError(err).en });
      });
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tick, ...deps]);
  return { ...state, reload: () => setTick((t) => t + 1) } as Load<T> & { reload: () => void };
}
