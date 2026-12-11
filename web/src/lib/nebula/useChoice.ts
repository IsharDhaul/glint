"use client";

import { useCallback, useSyncExternalStore } from "react";
import { useNebulaOptions } from "@/lib/api/hooks";
import { type Choice, CHOICE_KEY, chooseFrom, readStoredChoice, writeChoice } from "./choice";

// The model and effort the composer will send, shared by every bar on the page (Home has two) and
// kept per browser. A change in one bar, or in another tab, shows in all of them.

const listeners = new Set<() => void>();
const notify = () => listeners.forEach((l) => l());
const subscribe = (l: () => void) => {
  listeners.add(l);
  const onStorage = (e: StorageEvent) => e.key === CHOICE_KEY && l();
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(l);
    window.removeEventListener("storage", onStorage);
  };
};
// The raw string, so the snapshot is stable between renders.
const snapshot = () => {
  try {
    return window.localStorage.getItem(CHOICE_KEY);
  } catch {
    return null;
  }
};

export function useNebulaChoice() {
  const options = useNebulaOptions();
  const raw = useSyncExternalStore(subscribe, snapshot, () => null);
  const choice: Choice | null = options.data ? chooseFrom(options.data, raw === null ? null : readStoredChoice({ getItem: () => raw })) : null;
  const setChoice = useCallback((c: Choice) => {
    writeChoice(c);
    notify();
  }, []);
  return { options, choice, setChoice } as const;
}
