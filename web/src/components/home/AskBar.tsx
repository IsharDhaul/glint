"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { type RefObject, useEffect, useRef, useState } from "react";
import { useSky } from "@/components/sky/SkyProvider";
import { NebulaPickers } from "@/components/nebula/chat/Pickers";
import { useSkyFocus } from "@/components/sky/useSkyFocus";
import { PromptBar, type PromptState } from "@/components/ui/PromptBar";
import { api, unwrap } from "@/lib/api/client";
import { queryKeys, usePitches, usePresets } from "@/lib/api/hooks";
import { type Asked, ask, type Destination, destination } from "@/lib/ask";
import { formatCount, formatUsd } from "@/lib/format";
import { costView } from "@/lib/generate";

// Home's prompt bar with its behaviour (WT-59): it reads what you typed with `ask()` (rules, no
// model), says where it will go before you send, and on send marks the sky's working state and
// opens the page. Nothing here calls a model; a page it opens may, and then the line under the
// bar says what that costs, from the same meter the Generate report flow reads (WT-53).

export const EXAMPLES = ["Find quality compounders under 20x earnings", "What protects Adobe's margin?", "Pitch Adobe long, ten slides", "Should the fund buy Adobe?"] as const;

const PREVIEW_MS = 280;
/** "Add a filing" starts a filing request; the company is the user's to type. */
export const FILING_START = "Read the annual report of ";

interface Reading {
  text: string;
  asked: Asked;
  dest: Destination;
}

/**
 * What the router reads: the presets, the stored pitches and the company search, all the API's
 * own and cached as the rest of the app caches them. `load()` waits for the lists, so a request
 * sent before they arrive is routed on them, not on nothing.
 */
function useSources() {
  const client = useQueryClient();
  // Read them on load, so the cache is warm by the time anyone types.
  usePresets();
  usePitches();
  const search = (q: string) =>
    client
      .fetchQuery({ queryKey: queryKeys.search(q), queryFn: () => unwrap(api.GET("/api/search", { params: { query: { q } } })), staleTime: 60_000 })
      .then((r) => r.results);
  const load = async () => {
    const [presets, pitches] = await Promise.all([
      client.fetchQuery({ queryKey: queryKeys.presets, queryFn: () => unwrap(api.GET("/api/presets")), staleTime: Infinity }).then((r) => r.presets),
      client
        .fetchQuery({ queryKey: queryKeys.pitches, queryFn: () => unwrap(api.GET("/api/pitches")), staleTime: Infinity })
        .then((r) => r.pitches)
        .catch(() => []),
    ]);
    return { presets, pitches, search };
  };
  return load;
}

/** What a model call on the page it opens would cost: the meter's own figures, never a typed amount. */
function CostLine({ reading }: { reading: Reading }) {
  const kind = reading.dest.model;
  const ticker = reading.asked.ticker ?? "";
  const usage = useQuery({ queryKey: queryKeys.usage, queryFn: () => unwrap(api.GET("/api/usage")), enabled: kind !== null, staleTime: Infinity });
  // The stored report says how many sections a narrative would write (a call each). Reading it never calls a model.
  const research = useQuery({
    queryKey: queryKeys.research(ticker),
    queryFn: () => unwrap(api.GET("/api/research/{ticker}", { params: { path: { ticker } } })),
    enabled: kind === "report" && ticker !== "",
    staleTime: Infinity,
  });
  const u = usage.data;
  if (!kind || !u) return null;
  if (!u.model_available) return <> No model key is set, so nothing there can use one.</>;
  if (kind === "debate") return <> Starting a debate there runs Nebula&apos;s agents, and a run stops at {formatUsd(u.run_budget_usd)}.</>;
  const sections = research.data?.report?.sections.length ?? null;
  const c = costView(u, sections);
  if (c.estimate !== null)
    return (
      <>
        {" "}
        Writing its narrative costs about <span className="num text-ink">{formatUsd(c.estimate)}</span> ({formatCount(sections ?? 0)} sections at your average this month); opening it costs nothing.
      </>
    );
  return <> Writing its narrative asks Nebula, and a run stops at {formatUsd(c.runCap)}; opening it costs nothing.</>;
}

/** The text while the page opens (MOTION.md §9: the text always says what the sky shows). */
export const sendingText = (d: Destination): string => (d.says.startsWith("Opens ") ? `Opening ${d.says.slice(6).split(". ")[0]!.replace(/\.$/, "")}…` : d.says);

export function AskBar({ id, shortcut = false, inputRef: given, className = "" }: { id: string; shortcut?: boolean; inputRef?: RefObject<HTMLTextAreaElement | null>; className?: string }) {
  const router = useRouter();
  const sky = useSky();
  const load = useSources();
  const own = useRef<HTMLTextAreaElement>(null);
  const input = given ?? own;
  const bar = useRef<HTMLFormElement>(null);
  const [text, setText] = useState("");
  const [reading, setReading] = useState<Reading | null>(null);
  const [state, setState] = useState<PromptState>("idle");
  const [said, setSaid] = useState<string | null>(null);
  // Dust frames the prompt bar (MOTION.md §5, acts 0 and 6); it is not a stop on the rail.
  useSkyFocus(bar, { rail: false });

  const latest = useRef(load);
  useEffect(() => {
    latest.current = load;
  });

  // Read the sentence as it is typed, so the line under the bar says where it will go before sending.
  const trimmed = text.trim();
  useEffect(() => {
    if (!trimmed) return;
    let live = true;
    const timer = window.setTimeout(() => {
      void (async () => {
        const s = await latest.current();
        const asked = await ask(trimmed, s);
        if (live) setReading({ text: trimmed, asked, dest: destination(asked, s.pitches) });
      })().catch(() => undefined);
    }, PREVIEW_MS);
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [trimmed]);

  // ⌘K on Home: the first press focuses the bar; with the bar focused the palette has it (decisions file).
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

  // One request at a time: a second click while the first is still finding its page is ignored.
  const sending = useRef(false);
  const send = async (raw: string) => {
    const t = raw.trim();
    if (!t || sending.current) return;
    sending.current = true;
    setText(t);
    let r = reading?.text === t ? reading : null;
    if (!r) {
      try {
        const s = await latest.current();
        const asked = await ask(t, s);
        r = { text: t, asked, dest: destination(asked, s.pitches) };
      } catch {
        sending.current = false;
        setState("miss");
        setSaid("Glint's API didn't answer, so nothing was opened. Try again in a moment.");
        return;
      }
      setReading(r);
    }
    if (!r.dest.href) {
      sending.current = false;
      setState("miss");
      setSaid(r.dest.says);
      return;
    }
    setState("sent");
    setSaid(sendingText(r.dest));
    sky.setWork("sent", bar);
    router.push(r.dest.href);
  };

  const current = trimmed && reading?.text === trimmed ? reading : null;
  const status =
    state === "sent" || state === "miss" ? (
      said
    ) : current ? (
      <>
        {current.dest.says}
        <CostLine reading={current} />
      </>
    ) : null;

  return (
    <div className={className}>
      <PromptBar
        id={id}
        value={text}
        onChange={(v) => {
          setText(v);
          if (state !== "sent") {
            setState(v.trim() ? "previewing" : "idle");
            setSaid(null);
          }
        }}
        onSubmit={(t) => void send(t)}
        onAddFiling={() => {
          setText(FILING_START);
          setState("previewing");
          setSaid(null);
          const el = input.current;
          if (el) {
            el.focus();
            requestAnimationFrame(() => el.setSelectionRange(FILING_START.length, FILING_START.length));
          }
        }}
        examples={EXAMPLES}
        state={state}
        status={status}
        inputRef={input}
        barRef={bar}
        pickers={<NebulaPickers />}
      />
      <ul aria-label="Examples" data-attention={state === "miss" ? "true" : undefined} className="group/examples mt-4 flex flex-wrap justify-center gap-2.5">
        {EXAMPLES.map((ex) => (
          <li key={ex}>
            <button
              type="button"
              onClick={() => void send(ex)}
              disabled={state === "sent"}
              className="inline-flex h-9.5 items-center rounded-full bg-ground/55 px-3.75 text-label text-ink-soft ring-1 ring-line transition-[color,box-shadow,translate] duration-(--dur-fast) ease-(--ease-standard) group-data-attention/examples:text-ink group-data-attention/examples:ring-brand-soft/60 hover:text-ink hover:ring-line-strong focus-visible:text-ink pointer-fine:hover:-translate-y-0.5"
            >
              {ex}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
