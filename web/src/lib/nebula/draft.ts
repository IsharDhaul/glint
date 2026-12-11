// The draft (WT-73, docs/design/MOTION.md §9a): the words in Home's bar and in Nebula's composer,
// and where the caret is, kept outside React so both bars read the same thing. Typing in Home's
// bar writes here and travels to /nebula; the composer mounts with what is here, so a keystroke
// made while the page changes lands in the draft and is never lost. Nothing here sends anything.

import { useCallback, useSyncExternalStore } from "react";

export interface Draft {
  text: string;
  /** The caret, or the selection: offsets into `text`. */
  start: number;
  end: number;
}

const EMPTY: Draft = Object.freeze({ text: "", start: 0, end: 0 });

let current: Draft = EMPTY;
const listeners = new Set<() => void>();

const clampTo = (n: number, text: string): number => Math.max(0, Math.min(text.length, Math.round(n)));

export const draft = {
  get: (): Draft => current,
  /** Set the words; the caret defaults to their end. Listeners hear only a change. */
  set(text: string, start: number = text.length, end: number = start): void {
    const next = { text, start: clampTo(start, text), end: clampTo(Math.max(start, end), text) };
    if (next.text === current.text && next.start === current.start && next.end === current.end) return;
    current = next;
    for (const cb of listeners) cb();
  },
  /** Move the caret without changing the words. */
  caret(start: number, end: number = start): void {
    draft.set(current.text, start, end);
  },
  subscribe(cb: () => void): () => void {
    listeners.add(cb);
    return () => listeners.delete(cb);
  },
  /** Tests only: back to empty, no listeners told. */
  reset(): void {
    current = EMPTY;
  },
};

const getText = (): string => current.text;
const getServerText = (): string => "";

/** The draft's words as React state: `[text, setText]`, for a controlled text box. */
export function useDraftText(): [string, (text: string) => void] {
  const text = useSyncExternalStore(draft.subscribe, getText, getServerText);
  const set = useCallback((t: string) => draft.set(t), []);
  return [text, set];
}

// ---------------------------------------------------------------------------------- the trigger

/** What an `input` event says about itself (InputEvent). */
export interface InputFacts {
  inputType: string;
  isComposing: boolean;
}

/**
 * The input types that put a printable character in the box: typing, a paste, a drop, the
 * system's replacement (autocorrect). Deleting, undo, a new line (Shift+Enter) and formatting
 * are not printable characters, so they stay on Home.
 */
const PRINTABLE = new Set(["insertText", "insertFromPaste", "insertFromDrop", "insertReplacementText", "insertFromYank"]);

/**
 * Whether an `input` event in Home's bar travels to /nebula (MOTION.md §9a): a printable
 * character, a paste counting as one; never while an input method is composing (the composed text
 * travels at compositionend, whole). A key pressed with ⌘ or Ctrl inserts nothing, so it never
 * reaches here as an insert, except ⌘V, which is a paste and counts.
 */
export function travelsOn(e: InputFacts): boolean {
  return !e.isComposing && PRINTABLE.has(e.inputType);
}

/** Whether `compositionend` travels: the input method finished and left text behind. */
export function travelsOnCompositionEnd(data: string | null | undefined): boolean {
  return typeof data === "string" && data.length > 0;
}

// ---------------------------------------------------------------------------------- the arrival

/**
 * How an arrival at /nebula moves:
 * - `first`: the first in this session with the sky moving: the glide (`slow`), the crossfade and the galaxy.
 * - `again`: a later one in the session: the glide and the crossfade on `base`, no galaxy.
 * - `back`: from /nebula back to Home: the bar glides back on `base`, no galaxy.
 * - `instant`: reduced motion, a still sky, or no view transitions: the route changes at once.
 */
export type ArrivalMode = "first" | "again" | "back" | "instant";

/** The sessionStorage key that says this tab has arrived once (MOTION.md §9a: "a second arrival"). */
export const ARRIVED_KEY = "glint.nebula.arrived";

/** Which bar the words travelled from: the hero's, or the closing one at the foot of Home. */
export type BarId = string;

export interface Arrival {
  mode: ArrivalMode;
  /** The Home bar the words came from, which glides back on `back`. */
  from: BarId | null;
  /** True from the trigger until the composer has taken the words (or Home has them back). */
  pending: boolean;
}

let arrival: Arrival = { mode: "instant", from: null, pending: false };

/** Pure: the mode an arrival takes. */
export function arrivalMode(o: { still: boolean; viewTransitions: boolean; arrivedBefore: boolean }): Exclude<ArrivalMode, "back"> {
  if (o.still || !o.viewTransitions) return "instant";
  return o.arrivedBefore ? "again" : "first";
}

const storage = (): Storage | null => {
  try {
    return typeof window === "undefined" ? null : window.sessionStorage;
  } catch {
    return null;
  }
};

export const arrivals = {
  get: (): Arrival => arrival,
  /** Has this tab arrived at /nebula from Home before? */
  arrivedBefore: (): boolean => storage()?.getItem(ARRIVED_KEY) === "1",
  /** The trigger fired: remember the mode and the bar, and that this tab has now arrived once. */
  start(mode: ArrivalMode, from: BarId | null): void {
    arrival = { mode, from, pending: true };
    if (mode === "first" || mode === "again" || mode === "instant") storage()?.setItem(ARRIVED_KEY, "1");
  },
  /** The page the words went to has them: nothing is pending. The mode is kept for the CSS until `clear`. */
  land(): Arrival {
    const was = arrival;
    arrival = { ...arrival, pending: false };
    return was;
  },
  clear(): void {
    arrival = { mode: "instant", from: null, pending: false };
  },
};
