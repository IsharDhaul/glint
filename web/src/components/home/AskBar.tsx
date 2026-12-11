"use client";

import { useRouter } from "next/navigation";
import { type RefObject, useEffect, useLayoutEffect, useRef, useState } from "react";
import { NebulaPickers } from "@/components/nebula/chat/Pickers";
import { useSkyStill } from "@/components/sky/SkyProvider";
import { useSkyFocus } from "@/components/sky/useSkyFocus";
import { prefersReducedMotion } from "@/components/ui/motion";
import { PromptBar, type PromptState } from "@/components/ui/PromptBar";
import { arrivalMode, arrivals, draft, fillBox, travelsOn, travelsOnCompositionEnd, useDraftText } from "@/lib/nebula/draft";

// Home's prompt bar (WT-59; the arrival since WT-73, docs/design/MOTION.md §9a). Typing in it
// carries you to Nebula's page with your words: the first printable character (a paste counts;
// not while an input method composes, not a shortcut) writes the draft and opens /nebula, where
// the composer takes the words, the focus and the caret in the same commit. Enter and the example
// chips travel too. Travelling sends nothing and calls no model (CHAT.md C5); on /nebula, Enter does.

export const EXAMPLES = ["Find quality compounders under 20x earnings", "What protects Adobe's margin?", "Pitch Adobe long, ten slides", "Should the fund buy Adobe?"] as const;

/** "Add a filing" starts a filing request; the company is the user's to type. */
export const FILING_START = "Read the annual report of ";

/** Where the words go. */
export const NEBULA_PATH = "/nebula";

/** What the line under the bar says while the page changes (MOTION.md §9: the text says what the sky shows). */
export const TRAVELLING_TEXT = "Opening Nebula with your words. Nothing is sent until you send it there.";

/**
 * Phones and tablets travel on send, not on the first character: moving focus between two text
 * boxes outside a tap drops the on-screen keyboard on iOS (CHAT.md §8; the decisions file says how
 * this was decided).
 */
export const travelsOnSend = (): boolean => typeof matchMedia === "function" && matchMedia("(pointer: coarse)").matches;

export function AskBar({ id, shortcut = false, inputRef: given, className = "" }: { id: string; shortcut?: boolean; inputRef?: RefObject<HTMLTextAreaElement | null>; className?: string }) {
  const router = useRouter();
  const still = useSkyStill();
  const own = useRef<HTMLTextAreaElement>(null);
  const input = given ?? own;
  const bar = useRef<HTMLFormElement>(null);
  const [text, setText] = useDraftText();
  const [state, setState] = useState<PromptState>("idle");
  // Dust frames the prompt bar (MOTION.md §5, acts 0 and 6); it is not a stop on the rail.
  useSkyFocus(bar, { rail: false });

  // The page the words go to is ready before anyone types.
  useEffect(() => {
    router.prefetch(NEBULA_PATH);
  }, [router]);

  // ⌘K on Home: the first press focuses the bar; with the bar focused the palette has it (WT-59's decisions file).
  useEffect(() => {
    if (!shortcut) return;
    const onKey = (e: KeyboardEvent) => {
      if (!((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k")) return;
      // In either bar ⌘K is the palette's; elsewhere on Home it focuses this one.
      if (document.activeElement?.closest(".prompt-bar") || document.querySelector("[role='dialog']")) return;
      e.preventDefault();
      input.current?.focus();
    };
    document.addEventListener("keydown", onKey, { capture: true });
    return () => document.removeEventListener("keydown", onKey, { capture: true });
  }, [shortcut, input]);

  // One trip: a second trigger while the page changes does nothing. The bar keeps taking keys
  // meanwhile (it is never read-only), and every key lands in the draft.
  const travelling = useRef(false);
  const travel = () => {
    if (travelling.current) return;
    travelling.current = true;
    const el = input.current;
    if (el) draft.set(el.value, el.selectionStart, el.selectionEnd);
    const mode = arrivalMode({ still: still || prefersReducedMotion(), viewTransitions: typeof document.startViewTransition === "function", arrivedBefore: arrivals.arrivedBefore() });
    arrivals.start(mode, id, { width: bar.current?.getBoundingClientRect().width ?? 0 });
    setState("sent");
    router.push(NEBULA_PATH);
  };
  const latest = useRef(travel);
  useLayoutEffect(() => {
    latest.current = travel;
  });

  // The trigger reads the input event itself: what kind of input it was, and whether an input
  // method is composing. The composed text travels whole when the composition ends.
  useEffect(() => {
    const el = input.current;
    if (!el) return;
    const onInput = (e: Event) => {
      const ie = e as InputEvent;
      // Every input writes the draft here, from the box itself. React's onChange can't be relied on
      // for this: once the new page has rendered and waits to commit, it stops reaching this box,
      // and the keys pressed in that moment would be in the box and nowhere else (the e2e test
      // lost exactly those).
      draft.set(el.value, el.selectionStart, el.selectionEnd);
      if (!travelsOnSend() && travelsOn({ inputType: ie.inputType ?? "", isComposing: ie.isComposing })) latest.current();
    };
    const onEnd = (e: CompositionEvent) => {
      if (!travelsOnSend() && travelsOnCompositionEnd(e.data)) latest.current();
    };
    // The caret, as it moves: the composer puts it back where it was.
    const onSelection = () => {
      if (document.activeElement === el && el.value === draft.get().text) draft.caret(el.selectionStart, el.selectionEnd);
    };
    el.addEventListener("input", onInput);
    el.addEventListener("compositionend", onEnd);
    document.addEventListener("selectionchange", onSelection);
    return () => {
      el.removeEventListener("input", onInput);
      el.removeEventListener("compositionend", onEnd);
      document.removeEventListener("selectionchange", onSelection);
    };
  }, [input]);

  return (
    <div className={className}>
      <PromptBar
        id={id}
        value={text}
        onChange={setText}
        onSubmit={() => travel()}
        onAddFiling={() => {
          draft.set(FILING_START);
          const el = input.current;
          if (el) {
            el.focus();
            requestAnimationFrame(() => el.setSelectionRange(FILING_START.length, FILING_START.length));
          }
        }}
        examples={EXAMPLES}
        state={state === "sent" ? "previewing" : "idle"}
        status={state === "sent" ? TRAVELLING_TEXT : null}
        inputRef={input}
        barRef={bar}
        pickers={<NebulaPickers />}
      />
      <ul aria-label="Examples" className="group/examples mt-4 flex flex-wrap justify-center gap-2.5">
        {EXAMPLES.map((ex) => (
          <li key={ex}>
            <button
              type="button"
              onClick={() => {
                // A chip travels with its words in the composer; it sends nothing (CHAT.md C5).
                draft.set(ex);
                travel();
              }}
              className="inline-flex h-9.5 items-center rounded-full bg-ground/55 px-3.75 text-label text-ink-soft ring-1 ring-line transition-[color,box-shadow,translate] duration-(--dur-fast) ease-(--ease-standard) hover:text-ink hover:ring-line-strong focus-visible:text-ink pointer-fine:hover:-translate-y-0.5"
            >
              {ex}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

/**
 * The composer's side of the arrival: on the commit that mounts it after a trip from Home, it takes
 * the whole draft, the focus and the caret, in a layout effect (so before any key can land
 * anywhere else). Returns the
 * arrival it landed, or null when the page was opened some other way.
 */
export function useArrivalLanding(input: RefObject<HTMLTextAreaElement | null>) {
  const [landed] = useState(() => (arrivals.get().pending && arrivals.get().mode !== "back" ? arrivals.get() : null));
  useLayoutEffect(() => {
    if (!arrivals.get().pending || arrivals.get().mode === "back") return;
    arrivals.land();
    const el = input.current;
    if (!el) return;
    fillBox(el);
    el.focus({ preventScroll: true });
    // Focusing can move the caret: put it back where it was on Home.
    fillBox(el);
  }, [input]);
  return landed;
}
