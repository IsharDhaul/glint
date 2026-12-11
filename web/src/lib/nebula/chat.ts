// Nebula's chat (WT-72, docs/nebula/CHAT.md): the pure half of the page. A chat is a list of
// stored items; here they become replies (a question, its steps, its end), each step a line in
// words, and each way a reply can end without an answer a sentence. Nothing here fetches.

import { byDay } from "@/components/room/session";
import type { components } from "@/lib/api/types";

type S = components["schemas"];
export type Item = S["ConversationItem"];
export type Summary = S["ConversationSummary"];
export type Conversation = S["ConversationResponse"];
export type Options = S["NebulaOptionsResponse"];
export type Effort = S["ChatEffort"];
export type Figure = S["ChatFigure"];
export type Excerpt = S["ChatExcerpt"];
export type ToolCall = S["ChatToolCall"];
export type ToolResult = S["ChatToolResult"];
export type Answer = S["ChatAnswer"];
export type Plain = S["ChatPlain"];
export type PlainReason = S["ChatPlainReason"];
export type ChatAction = S["ChatAction"];

/** Anthropic's own names for the effort levels (CHAT.md A4). */
export const EFFORT_LABEL: Record<Effort, string> = { low: "Low", medium: "Medium", high: "High", xhigh: "Extra high", max: "Max" };

/** A model by Anthropic's name, from the options; the id itself when the options don't list it. */
export function modelLabel(options: Pick<Options, "models"> | undefined, id: string | null | undefined): string {
  if (!id) return "";
  return options?.models.find((m) => m.id === id)?.label ?? id;
}

// ---------------------------------------------------------------------------------------------
// Replies

export type Step = { call: ToolCall; result: ToolResult | null; at: string; seq: number };
export type Reply = {
  turnId: string;
  /** What the person asked; null only for a reply whose question is not stored (never, today). */
  user: { text: string; at: string } | null;
  steps: Step[];
  /** The answer or the plain view that ends it; null while Nebula works. */
  end: Item | null;
};

/** The chat's items as replies, in order: each question, the tool calls it led to (each paired
 * with its result), then its answer or plain view. Items may arrive twice (a stream that
 * reconnects); an item already placed is left as it is. */
export function replies(items: readonly Item[]): Reply[] {
  const sorted = [...items].sort((a, b) => a.seq - b.seq);
  const out: Reply[] = [];
  const byTurn = new Map<string, Reply>();
  const seen = new Set<string>();
  for (const it of sorted) {
    if (seen.has(it.id)) continue;
    seen.add(it.id);
    let r = byTurn.get(it.turn_id);
    if (!r) {
      r = { turnId: it.turn_id, user: null, steps: [], end: null };
      byTurn.set(it.turn_id, r);
      out.push(r);
    }
    if (it.user) r.user = { text: it.user.text, at: it.created_at };
    else if (it.tool_call) r.steps.push({ call: it.tool_call, result: null, at: it.created_at, seq: it.seq });
    else if (it.tool_result) {
      const step = r.steps.find((s) => s.call.call_id === it.tool_result!.call_id);
      if (step) step.result = it.tool_result;
    } else if ((it.answer || it.plain) && !r.end) r.end = it;
  }
  return out;
}

/** The reply still being worked on, if any: the last one, with no end yet. */
export const working = (rs: readonly Reply[]): Reply | null => {
  const last = rs.at(-1);
  return last && !last.end ? last : null;
};

// ---------------------------------------------------------------------------------------------
// Steps in words

type Input = Record<string, unknown>;
const str = (v: unknown): string | null => (typeof v === "string" && v.trim() ? v.trim() : null);
const words = (id: string) => id.replaceAll("_", " ");
const possessive = (who: string) => (/s$/i.test(who) ? `${who}’` : `${who}’s`);

/**
 * What a step says, while it runs and once it is done, for each of Nebula's tools (CHAT.md §4).
 * The engine's own label is the fallback: a tool this table doesn't know, or an input without the
 * ticker or name a line needs, reads as the engine wrote it. Keys read from the input: `ticker`,
 * `query`, `metric`, `preset` (docs/decisions/WT-72.md).
 */
const TOOL_WORDS: Record<string, (i: Input) => [string, string] | null> = {
  find_company: (i) => {
    const q = str(i.query) ?? str(i.ticker);
    return q ? [`Looking up “${q}”`, `Looked up “${q}”`] : ["Looking up the company", "Looked up the company"];
  },
  company_snapshot: (i) => tick(i, (t) => [`Reading ${possessive(t)} metrics`, `Read ${possessive(t)} metrics`]),
  metric_history: (i) =>
    tick(i, (t) => {
      const m = str(i.metric);
      return m ? [`Reading ${possessive(t)} ${words(m)} history`, `Read ${possessive(t)} ${words(m)} history`] : [`Reading ${possessive(t)} history`, `Read ${possessive(t)} history`];
    }),
  explain_metric: (i) =>
    tick(i, (t) => {
      const m = str(i.metric);
      return m ? [`Tracing ${possessive(t)} ${words(m)} to its inputs`, `Traced ${possessive(t)} ${words(m)} to its inputs`] : null;
    }),
  metric_catalog: () => ["Reading the metric catalog", "Read the metric catalog"],
  financials: (i) => tick(i, (t) => [`Reading ${possessive(t)} financials`, `Read ${possessive(t)} financials`]),
  prices: (i) => tick(i, (t) => [`Reading ${possessive(t)} prices`, `Read ${possessive(t)} prices`]),
  list_presets: () => ["Listing the presets", "Listed the presets"],
  run_screen: (i) => {
    const p = str(i.preset);
    return p ? [`Running ${p}`, `Ran ${p}`] : ["Running a screen", "Ran a screen"];
  },
  filing_text: (i) => tick(i, (t) => [`Reading ${possessive(t)} annual report`, `Read ${possessive(t)} annual report`]),
  valuation: (i) => tick(i, (t) => [`Running ${possessive(t)} DCF and reverse DCF`, `Ran ${possessive(t)} DCF and reverse DCF`]),
  comps: (i) => tick(i, (t) => [`Comparing ${t} with its peers`, `Compared ${t} with its peers`]),
  stored_research: (i) => tick(i, (t) => [`Reading ${possessive(t)} stored research report`, `Read ${possessive(t)} stored research report`]),
  stored_pitch: (i) => tick(i, (t) => [`Reading ${possessive(t)} stored pitch`, `Read ${possessive(t)} stored pitch`]),
  fund_state: () => ["Reading the fund’s positions", "Read the fund’s positions"],
  mandate: () => ["Reading the mandate", "Read the mandate"],
  ledger: () => ["Reading the fund’s ledger", "Read the fund’s ledger"],
  build_meta: () => ["Reading what the build holds", "Read what the build holds"],
};

function tick(i: Input, f: (t: string) => [string, string] | null): [string, string] | null {
  const t = str(i.ticker);
  return t ? f(t.toUpperCase()) : null;
}

/** The step's line: "Read ADBE’s metrics · 14 figures" once done, "Reading ADBE’s metrics" while it runs. */
export function stepLine(step: Pick<Step, "call" | "result">): string {
  const pair = TOOL_WORDS[step.call.tool]?.(step.call.input) ?? null;
  const r = step.result;
  if (!r) return pair ? pair[0] : step.call.label;
  const head = pair ? pair[1] : step.call.label;
  if (!r.ok) return `${head} · ${r.error ?? "nothing came back"}`;
  return r.summary ? `${head} · ${r.summary}` : head;
}

/** What the page says while Nebula works: the step that is running (MOTION.md §9). */
export function workingText(r: Reply): string {
  const running = r.steps.find((s) => !s.result);
  if (running) return `${stepLine(running)}…`;
  if (r.steps.length === 0) return "Nebula is reading your question…";
  // Between rounds: the model is reading what came back, and either asks again or answers (whose
  // figures are then checked). The page can't tell which until the next item arrives.
  return "Nebula is working from what the tools printed…";
}

// ---------------------------------------------------------------------------------------------
// Plain views: a reply with no answer, and why

/** The reason in a few words: the plain view's heading. The engine's sentence follows it. */
export const PLAIN_TITLE: Record<PlainReason, string> = {
  no_api_key: "No model key is set",
  monthly_budget: "This month’s model budget is spent",
  run_budget: "This reply reached its cost cap",
  unpriced: "This model has no price in the config",
  refusal: "The model declined to answer",
  model_error: "The model didn’t answer",
  grounding_failed: "A figure in the answer couldn’t be traced",
  tool_rounds: "Nebula reached its limit of steps",
  too_long: "This chat is too long to send again",
};

/** Why a figure check failed, in the gateway's words: each reason once (a retry often fails the same way), three at most. */
export const groundingReasons = (p: Plain): string[] => [...new Set(p.grounding?.reasons ?? [])].slice(0, 3);

// ---------------------------------------------------------------------------------------------
// The chat's title (CHAT.md C8): its first message, cut to length

export const TITLE_MAX = 80;

/** A chat's title from its first message: one line, cut at a word to `TITLE_MAX` characters. */
export function titleFrom(text: string, max = TITLE_MAX): string {
  const one = text.replace(/\s+/g, " ").trim();
  if (one.length <= max) return one;
  const cut = one.slice(0, max - 1);
  const at = cut.lastIndexOf(" ");
  return `${(at > max / 2 ? cut.slice(0, at) : cut).replace(/[\s,.;:–—-]+$/, "")}…`;
}

// ---------------------------------------------------------------------------------------------
// The answer's prose with its cited figures linked

export type Segment = { text: string; figure?: Figure };

/**
 * The prose cut into plain text and cited figures. Each cited figure, in the order the answer
 * cites them, is linked at the first free place its printed text appears as a whole token (so
 * "8.9%" never matches inside "38.9%"). Two figures that print the same ("89.3%" for the TTM and
 * for the last fiscal year) take its first and second places in turn.
 */
export function linkFigures(text: string, cited: readonly Figure[]): Segment[] {
  const figs = cited.filter((f) => f.text && f.text !== "—" && f.text !== "n/m");
  const taken: { start: number; end: number; figure: Figure }[] = [];
  // Before: no letter, digit, point, sign or dollar ("38.9%" holds "8.9%"; "−8.7%" is not "8.7%").
  const freeBefore = (c: string | undefined) => c === undefined || !/[\w.$−+-]/.test(c);
  // After: no letter, digit or per cent; a full stop ends the sentence unless a digit follows it.
  // A full stop or comma followed by a digit continues the number ("1,234" is not "1,234,567").
  const freeAfter = (c: string | undefined, next: string | undefined) => c === undefined || (c === "." || c === "," ? !/\d/.test(next ?? "") : !/[\w%]/.test(c));
  for (const f of figs) {
    let from = 0;
    for (;;) {
      const at = text.indexOf(f.text, from);
      if (at < 0) break;
      const end = at + f.text.length;
      const free = !taken.some((t) => at < t.end && end > t.start);
      if (free && freeBefore(text[at - 1]) && freeAfter(text[end], text[end + 1])) {
        taken.push({ start: at, end, figure: f });
        break;
      }
      from = at + 1;
    }
  }
  taken.sort((a, b) => a.start - b.start);
  const out: Segment[] = [];
  let at = 0;
  for (const t of taken) {
    if (t.start > at) out.push({ text: text.slice(at, t.start) });
    out.push({ text: text.slice(t.start, t.end), figure: t.figure });
    at = t.end;
  }
  if (at < text.length) out.push({ text: text.slice(at) });
  return out;
}

/** The answer's paragraphs (split at blank lines), each with its figures linked. The links are
 * made over the whole answer first, so each figure links once in the whole answer and two that
 * print the same keep their order across paragraphs. */
export function linkParagraphs(text: string, cited: readonly Figure[]): Segment[][] {
  const out: Segment[][] = [[]];
  for (const seg of linkFigures(text, cited)) {
    if (seg.figure) {
      out.at(-1)!.push(seg);
      continue;
    }
    seg.text.split(/\n{2,}/).forEach((part, k) => {
      if (k > 0) out.push([]);
      if (part) out.at(-1)!.push({ text: part });
    });
  }
  return out.filter((p) => p.length > 0);
}

/** Every figure and excerpt the chat's tools printed, by id (the answer cites them by id). */
export function printed(items: readonly Item[]): { figures: Map<string, Figure>; excerpts: Map<string, Excerpt> } {
  const figures = new Map<string, Figure>();
  const excerpts = new Map<string, Excerpt>();
  for (const it of items) {
    for (const f of it.tool_result?.figures ?? []) figures.set(f.id, f);
    for (const e of it.tool_result?.excerpts ?? []) excerpts.set(e.id, e);
  }
  return { figures, excerpts };
}

// ---------------------------------------------------------------------------------------------
// The chat list

/** Chats grouped by the New York day of their last message, newest first ("Today", "Yesterday",
 * then "3 Dec 2026"), as the agent room groups its debates. */
export function chatsByDay(chats: readonly Summary[], now: Date = new Date()): { label: string; items: Summary[] }[] {
  return byDay(
    chats.map((c) => ({ created_at: c.updated_at, chat: c })),
    now,
  ).map((g) => ({ label: g.label, items: g.items.map((x) => x.chat) }));
}
