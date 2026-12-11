"use client";

import { type FormEvent, type KeyboardEvent, type ReactNode, type RefObject, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Icon } from "@/components/ui/Icon";
import { useReducedMotion } from "@/components/ui/motion";

// The prompt bar (WT-59, docs/design/DUNE.md §1; a composer since WT-72): a real form with a
// labelled, growing text box. What it does with the text is the caller's (Home's `ask()`, or a
// message to Nebula on /nebula); this is the text box, the Nebula chip with the caller's pickers,
// "Add a filing", the ⌘K hint and the send button, and the line under the bar that says what will
// happen before anything is sent. Home and /nebula use it at one size (WT-73 glides between them).

/** The text box grows with what is typed, up to this many lines, then scrolls. */
export const MAX_LINES = 8;

export type PromptState = "idle" | "previewing" | "sent" | "miss";

/** One character at a time, the four example prompts in turn, while the bar is empty and unfocused. */
const TYPE_MS = 42;
const ERASE_MS = 16;
const HOLD_MS = 2200;
const GAP_MS = 420;

function Ghost({ examples, paused }: { examples: readonly string[]; paused: boolean }) {
  const reduced = useReducedMotion();
  const [shown, setShown] = useState(examples[0] ?? "");
  const [visible, setVisible] = useState(true);
  const box = useRef<HTMLSpanElement>(null);
  const step = useRef({ i: 0, n: (examples[0] ?? "").length, typing: false });

  // Only while it can be seen: off screen or in a background tab it waits.
  useEffect(() => {
    const el = box.current;
    if (!el || typeof IntersectionObserver !== "function") return;
    const io = new IntersectionObserver(([e]) => setVisible(Boolean(e?.isIntersecting)));
    io.observe(el);
    return () => io.disconnect();
  }, []);

  useEffect(() => {
    if (paused || reduced || !visible || examples.length === 0) return;
    let timer = 0;
    const s = step.current;
    const tick = () => {
      const full = examples[s.i % examples.length] ?? "";
      if (s.typing) {
        s.n += 1;
        setShown(full.slice(0, s.n));
        if (s.n >= full.length) {
          s.typing = false;
          timer = window.setTimeout(tick, HOLD_MS);
        } else timer = window.setTimeout(tick, TYPE_MS);
      } else {
        s.n -= 1;
        setShown(full.slice(0, Math.max(0, s.n)));
        if (s.n <= 0) {
          s.i += 1;
          s.n = 0;
          s.typing = true;
          timer = window.setTimeout(tick, GAP_MS);
        } else timer = window.setTimeout(tick, ERASE_MS);
      }
    };
    // The first example is already in the page (server-rendered); start by holding it.
    timer = window.setTimeout(tick, HOLD_MS);
    return () => window.clearTimeout(timer);
  }, [paused, reduced, visible, examples]);

  return (
    <span ref={box} aria-hidden className={`pointer-events-none absolute inset-0 truncate text-muted ${paused ? "invisible" : ""}`}>
      {/* The caret is the typed text's own right edge: that box grows as letters arrive and its
          start never moves, so typing is no layout shift. */}
      <span className={reduced ? "" : "border-r-2 border-brand-soft/80 pr-px"}>{shown}</span>
    </span>
  );
}

export function PromptBar({
  id,
  value,
  onChange,
  onSubmit,
  onAddFiling,
  examples,
  state = "idle",
  status,
  inputRef,
  barRef,
  pickers,
  sendDisabled = false,
  label = "Ask Nebula",
  className = "",
}: {
  id: string;
  value: string;
  onChange: (v: string) => void;
  onSubmit: (text: string) => void;
  /** "Add a filing": the caller starts a filing request in the bar. */
  onAddFiling: () => void;
  /** Full requests the placeholder types in turn. */
  examples: readonly string[];
  state?: PromptState;
  /** What will happen, said before sending; or what happened. */
  status?: ReactNode;
  inputRef?: RefObject<HTMLTextAreaElement | null>;
  /** The bar's box, for the sky's working state (setWork('sent', barRef)). */
  barRef?: RefObject<HTMLFormElement | null>;
  /** The model and effort pickers, beside the Nebula chip (WT-72). */
  pickers?: ReactNode;
  /** Typing goes on, but Enter and the send button wait (Nebula is still answering). */
  sendDisabled?: boolean;
  label?: string;
  className?: string;
}) {
  const [focused, setFocused] = useState(false);
  const statusId = `${id}-status`;
  const sent = state === "sent";
  const blocked = sent || sendDisabled;
  const submit = (e?: FormEvent) => {
    e?.preventDefault();
    if (value.trim() && !blocked) onSubmit(value.trim());
  };
  // Enter sends; Shift+Enter is a new line. Not while an input method is composing a character.
  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key !== "Enter" || e.shiftKey || e.nativeEvent.isComposing || e.keyCode === 229) return;
    e.preventDefault();
    submit();
  };
  const own = useRef<HTMLTextAreaElement>(null);
  const box = inputRef ?? own;
  // The box is as tall as its text, from one line to MAX_LINES, before paint: growing follows the
  // typing (so it is not a layout shift) and nothing is drawn at the old height.
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    el.style.height = "auto";
    const line = parseFloat(getComputedStyle(el).lineHeight) || 34;
    const max = line * MAX_LINES;
    el.style.height = `${Math.min(el.scrollHeight, max)}px`;
    el.style.overflowY = el.scrollHeight > max + 1 ? "auto" : "hidden";
  }, [value, box]);
  return (
    <div className={className}>
      <form
        ref={barRef}
        onSubmit={submit}
        aria-label={label}
        data-state={state}
        className="prompt-bar @container/bar relative flex flex-col gap-4 rounded-[22px] bg-raised-sky px-5 pt-5 pb-4 text-left shadow-lift ring-1 ring-line-strong transition-[box-shadow] duration-(--dur-fast) focus-within:ring-brand-soft/70 sm:px-6.5"
      >
        <label htmlFor={id} className="sr-only">
          {label}
        </label>
        <div className="relative font-display text-title sm:text-[1.5rem] sm:leading-[2.125rem]">
          <textarea
            ref={box}
            id={id}
            rows={1}
            value={value}
            onChange={(e) => onChange(e.target.value)}
            onKeyDown={onKeyDown}
            onFocus={() => setFocused(true)}
            onBlur={() => setFocused(false)}
            autoComplete="off"
            spellCheck={false}
            enterKeyHint="send"
            aria-describedby={status ? statusId : undefined}
            readOnly={sent}
            className="block w-full resize-none overflow-hidden bg-transparent py-0.5 text-ink outline-none placeholder:text-transparent"
          />
          <Ghost examples={examples} paused={focused || value.length > 0} />
        </div>
        {/* One row from a 36rem bar up; below it the pickers take a line of their own, kept even
            before they load, so they never push the row onto a second line as they arrive. */}
        <div className="flex flex-wrap items-center gap-x-2.5 gap-y-2.5">
          <span className="inline-flex h-9.5 items-center gap-2 rounded-full bg-ground/55 px-3.75 text-label text-ink ring-1 ring-line" title="Nebula answers with sources, and writes reports, pitches and the debate">
            <Icon name="spark" className="fill-current text-[0.875rem] text-brand" />
            Nebula
          </span>
          <button
            type="button"
            onClick={onAddFiling}
            className="inline-flex h-9.5 items-center gap-2 rounded-full bg-ground/55 px-3.75 text-label text-ink-soft ring-1 ring-line transition-colors duration-(--dur-fast) hover:text-ink hover:ring-line-strong"
          >
            <Icon name="link" className="text-[0.875rem]" />
            Add a filing
          </button>
          <span className="flex-1" />
          {pickers !== undefined && <div className="order-last flex min-h-9.5 basis-full items-center gap-2 @[36rem]/bar:order-none @[36rem]/bar:basis-auto">{pickers}</div>}
          <kbd className="num hidden text-meta text-muted sm:inline">⌘K</kbd>
          <button
            type="submit"
            aria-label={`${label}: send`}
            disabled={blocked}
            className="inline-flex size-12 items-center justify-center rounded-[14px] bg-brand text-on-brand transition-[background-color,scale] duration-(--dur-instant) hover:bg-brand-soft active:scale-[0.97] disabled:opacity-70"
          >
            <Icon name="arrow-up" weight={600} className="text-[1.125rem]" />
          </button>
        </div>
      </form>
      {/* Room is kept for the line, so a sentence arriving never pushes the page down. It sits on a
          chip: it can carry a figure (a cost), and a figure never sits straight on the sky. */}
      <div className="mt-3 flex min-h-24 items-start justify-center sm:min-h-14">
        <p id={statusId} role="status" aria-live="polite" className={`max-w-full rounded-control px-3 py-1.5 text-label text-ink-soft ${status ? "bg-raised-sky ring-1 ring-line" : ""}`}>
          {status}
        </p>
      </div>
    </div>
  );
}
