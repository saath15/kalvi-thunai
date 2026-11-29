// "Something changed on the server" (by voice, or by a tap elsewhere): every loaded list refetches
// at once, quietly. The voice socket's data.changed messages end up here.
import { useSyncExternalStore } from "react";

let version = 0;
const listeners = new Set<() => void>();

export function dataChanged() {
  version += 1;
  listeners.forEach((l) => l());
}

const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => void listeners.delete(l);
};
const read = () => version;

export const useDataVersion = () => useSyncExternalStore(subscribe, read, read);
