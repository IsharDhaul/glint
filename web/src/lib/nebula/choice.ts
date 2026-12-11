// The composer's pickers remember the last model and effort per browser (WT-72 step 3). Only a
// choice the options still offer is used; anything else falls back to the config's defaults.

import type { Effort, Options } from "./chat";

export const CHOICE_KEY = "glint.nebula.choice";

export type Choice = { model: string; effort: Effort };

/** The stored choice, checked against what the options offer; each half falls back on its own. */
export function chooseFrom(options: Pick<Options, "models" | "efforts" | "default_model" | "default_effort">, stored: unknown): Choice {
  const s = (stored && typeof stored === "object" ? stored : {}) as Partial<Record<keyof Choice, unknown>>;
  const model = typeof s.model === "string" && options.models.some((m) => m.id === s.model) ? s.model : options.default_model;
  const effort = typeof s.effort === "string" && (options.efforts as string[]).includes(s.effort) ? (s.effort as Effort) : options.default_effort;
  return { model, effort };
}

/** What this browser chose last, as stored (unchecked); null when nothing is stored or it can't be read. */
export function readStoredChoice(storage: Pick<Storage, "getItem"> | null = safeStorage()): unknown {
  try {
    const raw = storage?.getItem(CHOICE_KEY);
    return raw ? (JSON.parse(raw) as unknown) : null;
  } catch {
    return null;
  }
}

export function writeChoice(c: Choice, storage: Pick<Storage, "setItem"> | null = safeStorage()): void {
  try {
    storage?.setItem(CHOICE_KEY, JSON.stringify(c));
  } catch {
    // Private mode or a full store: the choice lasts for this page only.
  }
}

function safeStorage(): Storage | null {
  try {
    return typeof window === "undefined" ? null : window.localStorage;
  } catch {
    return null;
  }
}
