// The agent room as a session (WT-60): the pure part. A debate becomes the list of events the
// stream would send, a replay is that list cut short, the plan is a checklist read from what has
// arrived, and each turn's tool rows are built from what it stored (its cited claims, its own
// choices, its grounding) and the report it read. Nothing here decides or computes a figure: it
// arranges what the API returns, and finds the report's own figures in a turn's text.

import type { components } from "@/lib/api/types";
import { formatDateEt, formatDateTimeEt, formatFrac } from "@/lib/format";
import { type Claim, claimValue } from "@/lib/research";
import { type Check, type Debate, ROLE_LABEL, terms, timeline, type Trigger, triggerText, type Turn, turnView } from "@/lib/room";
import { applyEvent, type RoomEvent } from "./stream";

type S = components["schemas"];
export type Report = S["ResearchReport"];

/** Every debate turn is written by Nebula, the thorough model (DUNE.md §1). Model ids stay in config/. */
export const AGENT_NAME = "Nebula";

// ---------------------------------------------------------------------------------------------
// Events and replay

/** A stored debate as the stream sends it (D21): turns and checks in the order they happened,
 * then the decision, then where it ended. */
export function eventsOf(d: Debate): RoomEvent[] {
  const base = { debate_id: d.id };
  const out: RoomEvent[] = timeline(d).map((s) => (s.kind === "turn" ? { ...base, kind: "turn", turn: s.turn } : { ...base, kind: "check", check: s.check }));
  // A decision follows its decision-time check; a rejection has none. timeline() puts that check last.
  if (d.decision) out.push({ ...base, kind: "decision", decision: d.decision });
  if (d.status !== "running") out.push({ ...base, kind: "status", status: d.status });
  return out;
}

/** The debate as it stood after its first `n` events: what a replay shows at step `n`. */
export function replayAt(d: Debate, n: number): Debate {
  const events = eventsOf(d);
  if (n >= events.length) return d;
  const start: Debate = { ...d, turns: [], checks: [], decision: null, status: "running" };
  return events.slice(0, Math.max(0, n)).reduce(applyEvent, start);
}

/** Replay speeds: the pause before each event, in milliseconds. Whole turns, never typed out. */
export const REPLAY_MS = { 1: 1600, 2: 800 } as const;
export type Speed = keyof typeof REPLAY_MS;

// ---------------------------------------------------------------------------------------------
// The plan

export type PlanKey = "propose" | "check-proposal" | "risk" | "revise" | "check-revision" | "pm" | "decide" | "check-decision";
export type PlanState = "done" | "current" | "pending" | "skipped" | "failed" | "stopped";
export type PlanStep = { key: PlanKey; label: string; state: PlanState; note: string | null };

const PLAN: readonly { key: PlanKey; label: string }[] = [
  { key: "propose", label: "Analyst proposes" },
  { key: "check-proposal", label: "Limit check" },
  { key: "risk", label: "Risk manager" },
  { key: "revise", label: "Analyst revises" },
  { key: "check-revision", label: "Limit check" },
  { key: "pm", label: "Portfolio manager" },
  { key: "decide", label: "Your decision" },
  { key: "check-decision", label: "Limit check at decision" },
];

/**
 * The fixed order of play as a checklist. A step is done when its event has arrived; a revision
 * the analyst never needed is skipped, not missing; a withheld turn or a failed check stops the
 * debate there (principles 10 and 11). While it runs, the first open step is the current one.
 */
export function plan(d: Debate): PlanStep[] {
  const turns = [...d.turns].sort((a, b) => a.order - b.order);
  const analysts = turns.filter((t) => t.agent === "analyst");
  const turnFor: Partial<Record<PlanKey, Turn>> = { propose: analysts[0], risk: turns.find((t) => t.agent === "risk"), revise: analysts[1], pm: turns.find((t) => t.agent === "pm") };
  const check = (stage: S["LimitStage"]) => d.checks.find((c) => c.stage === stage);
  const checkFor: Partial<Record<PlanKey, Check>> = { "check-proposal": check("proposal"), "check-revision": check("revision"), "check-decision": check("decision") };
  const movedOn = d.status !== "running";
  const steps: PlanStep[] = [];
  let stopped = false;
  for (const { key, label } of PLAN) {
    const t = turnFor[key];
    const c = checkFor[key];
    let state: PlanState = "pending";
    let note: string | null = null;
    if (stopped) state = "stopped";
    else if (t) {
      state = t.withheld || !t.output ? "failed" : "done";
      if (state === "failed") note = "Withheld";
    } else if (c) {
      state = c.passed || c.max_size > 0 ? "done" : "failed";
      if (state === "failed") note = "No size passes";
      else if (!c.passed) note = `Cut to ${formatFrac(c.max_size)}`;
    } else if (key === "decide" && d.decision) {
      state = "done";
      note = d.decision.outcome === "reject" ? "Rejected" : d.decision.size !== null ? formatFrac(d.decision.size) : null;
    } else if ((key === "revise" || key === "check-revision") && turnFor.risk && !turnFor.revise && (turnFor.pm || movedOn)) {
      state = "skipped";
      note = key === "revise" ? "Not needed" : null;
    } else if (key === "check-decision" && d.decision?.outcome === "reject") {
      state = "skipped";
      note = "Nothing to check";
    }
    if (state === "failed") stopped = true;
    steps.push({ key, label, state, note });
  }
  // A debate stopped without a failed step (blocked at the start, or withheld before any turn).
  if (movedOn && (d.status === "withheld" || d.status === "blocked") && !steps.some((s) => s.state === "failed")) {
    const first = steps.find((s) => s.state === "pending");
    if (first) {
      first.state = "failed";
      first.note = d.status === "withheld" ? "Withheld" : "No size passes";
    }
    for (const s of steps) if (s.state === "pending") s.state = "stopped";
  }
  if (d.status === "running") {
    const open = steps.find((s) => s.state === "pending");
    if (open && open.key !== "decide" && open.key !== "check-decision") open.state = "current";
  } else if (d.status === "awaiting_decision") {
    const decide = steps.find((s) => s.key === "decide");
    if (decide && decide.state === "pending") decide.state = "current";
  }
  return steps;
}

const WORKING: Partial<Record<PlanKey, string>> = {
  propose: "Analyst is reading the research report…",
  "check-proposal": "Checking the proposal against the mandate…",
  risk: "Risk manager is reading…",
  revise: "Analyst is revising…",
  "check-revision": "Checking the revised size against the mandate…",
  pm: "Portfolio manager is reading…",
};

/** The one line shown between turns: who is working now. Null when nobody is. */
export function workingLine(d: Debate): string | null {
  if (d.status !== "running") return null;
  const cur = plan(d).find((s) => s.state === "current");
  return cur ? (WORKING[cur.key] ?? null) : null;
}

// ---------------------------------------------------------------------------------------------
// Tool rows

/** Where a figure came from, down to its filing when it has one. */
export type Figure = { claim: Claim; text: string };

export const ROW_KINDS = ["read", "figures", "choices", "grounding"] as const;

export type ToolRow =
  | { kind: "read"; label: string; detail: string; figures: Figure[] }
  | { kind: "figures"; label: string; detail: string; figures: Figure[]; unmatched: string[] }
  | { kind: "choices"; label: string; detail: string; items: string[] }
  | { kind: "grounding"; label: string; detail: string; grounded: boolean };

// Figures as a turn writes them: −6.6%, 11.6x, $10.6B, $512.08, 0.8x, 53 d, 12.0 pp.
const FIGURE = /(?<![\w.])[−-]?\$?\d(?:[\d,]*\d)?(?:\.\d+)?(?:\s?(?:%|x|pp|[KMBT]\b|d\b))?/g;
// Dates are not figures: "2025-09-30" would read as 2025, −09 and −30.
const DATE = /\b\d{4}-\d{2}-\d{2}\b/g;
const norm = (s: string) => s.replaceAll("−", "-").replaceAll(",", "").replace(/\s+/g, "");

/** The figures written in a turn's text, as written ("11.6x", "$10.6B"), in order, once each. */
export function figuresWritten(text: string): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const m of text.replace(DATE, " ").matchAll(FIGURE)) {
    const raw = m[0].trim();
    // A bare small integer ("three", list numbers, years) is not a figure a turn cites.
    if (/^\d{1,4}$/.test(raw)) continue;
    const k = norm(raw);
    if (!seen.has(k)) {
      seen.add(k);
      out.push(raw);
    }
  }
  return out;
}

/** The report's claims that a turn's text writes, matched on the report's own formatting. */
export function figuresIn(text: string, claims: readonly Claim[]): { found: Figure[]; unmatched: string[] } {
  const byText = new Map<string, Claim>();
  for (const c of claims) {
    const t = norm(claimValue(c));
    const neg = t.startsWith("-") ? t.slice(1) : null;
    // Two claims can share a figure (a metric and its comps row): prefer the one with a filing.
    const better = (k: string) => {
      const had = byText.get(k);
      return !had || (!had.accession && !!c.accession);
    };
    if (better(t)) byText.set(t, c);
    // "down 32.5%" writes −32.5% without its sign; take the bare form only if nothing else has it.
    if (neg && !byText.has(neg)) byText.set(neg, c);
  }
  const found: Figure[] = [];
  const unmatched: string[] = [];
  const used = new Set<string>();
  for (const w of figuresWritten(text)) {
    const c = byText.get(norm(w));
    if (c && !used.has(c.id)) {
      used.add(c.id);
      found.push({ claim: c, text: claimValue(c) });
    } else if (!c) unmatched.push(w);
  }
  return { found, unmatched };
}

/** A turn's own numbers: its size and choices, which its text may repeat. Not facts (principle 10). */
function ownNumbers(t: Turn, d: Debate): Set<string> {
  const v = turnView(t);
  const nums = [v.size, v.conviction, ...v.triggers.map((x) => (x.threshold === null ? null : Math.abs(x.threshold)))].filter((n): n is number => n !== null).map(formatFrac);
  if (v.reviewDays !== null) nums.push(String(v.reviewDays));
  // A turn may repeat a size or trigger another agent chose, a size a check allowed, or a limit.
  for (const o of d.turns) {
    const ov = turnView(o);
    if (ov.size !== null) nums.push(formatFrac(ov.size));
    for (const x of ov.triggers) if (x.threshold !== null) nums.push(formatFrac(x.threshold), formatFrac(Math.abs(x.threshold)));
  }
  for (const c of d.checks) {
    nums.push(formatFrac(c.max_size));
    for (const r of c.results) if (r.threshold !== null) nums.push(formatFrac(Math.abs(r.threshold)), `${Math.round(Math.abs(r.threshold) * 100)}%`);
  }
  return new Set(nums.map(norm));
}

const shortId = (id: string) => id.slice(0, 8);

/**
 * One collapsed row per thing the agent did (brief step 3). The analyst read the research report
 * and cited claims by key; any turn's text may write figures, matched to the report's claims on
 * the report's own formatting; a turn's sizes, conviction and triggers are its choices; and every
 * turn was grounded, or withheld. No row shows a stress score: agents never see one (D9).
 */
export function toolRows(t: Turn, d: Debate, report: Report | null): ToolRow[] {
  if (t.withheld || !t.output) {
    return [{ kind: "grounding", label: "Withheld · a figure could not be traced", detail: "This turn failed its grounding check twice, so its text is not shown and the debate stopped here.", grounded: false }];
  }
  const v = turnView(t);
  const rows: ToolRow[] = [];
  const claims = report?.claims ?? [];
  const byKey = new Map(claims.map((c) => [c.key, c]));
  const reportName = report ? `research report ${shortId(report.id)}` : d.proposal.report_id ? `research report ${shortId(d.proposal.report_id)}` : "the research report";
  if (v.cited.length > 0) {
    const figures = v.cited.map((k) => byKey.get(k)).filter((c): c is Claim => c !== undefined).map((c) => ({ claim: c, text: claimValue(c) }));
    rows.push({
      kind: "read",
      label: `Read ${reportName} · ${v.cited.length} ${v.cited.length === 1 ? "claim" : "claims"} cited`,
      detail: report ? `Written ${formatDateEt(report.created_at)} on build ${report.build_id}.` : "The report isn't available, so the cited claims show by key only.",
      figures,
    });
  }
  const text = [v.prose, v.variantView, ...v.concerns].filter(Boolean).join("\n");
  if (report && text) {
    const { found, unmatched } = figuresIn(text, claims);
    const own = ownNumbers(t, d);
    const rest = unmatched.filter((w) => !own.has(norm(w)));
    const cited = new Set(v.cited);
    const fresh = found.filter((f) => !cited.has(f.claim.key));
    const total = found.length + rest.length;
    if (total > 0 && (fresh.length > 0 || v.cited.length === 0 || rest.length > 0)) {
      rows.push({
        kind: "figures",
        label: `Figures in its text · ${found.length} of ${total} found in the report`,
        detail:
          rest.length > 0
            ? "The rest come from the turn's other inputs (the fund as it stands, the report's digest): the engine's grounding check traced them there, and the report has no claim for them."
            : "Each matches a claim in the report, as the report formats it.",
        figures: found,
        unmatched: rest,
      });
    }
  }
  const choices = choiceItems(t);
  if (choices.length > 0) rows.push({ kind: "choices", label: `Its choices · ${choicesSummary(t)}`, detail: "Chosen by the model inside the ranges in config: choices, not facts (principle 10).", items: choices });
  rows.push({
    kind: "grounding",
    label: t.grounded ? "Grounded · every figure in its text traced" : "Not grounded",
    detail: t.grounded ? `Every number it wrote appears in its inputs or its own answer. ${AGENT_NAME}, prompt ${t.prompt_version}.` : `Its text was not checked against its inputs. ${AGENT_NAME}, prompt ${t.prompt_version}.`,
    grounded: t.grounded,
  });
  return rows;
}

function choicesSummary(t: Turn): string {
  const v = turnView(t);
  const parts = [v.size !== null ? `size ${formatFrac(v.size)}` : null, v.conviction !== null ? `conviction ${formatFrac(v.conviction)}` : null, v.triggers.length > 0 ? `${v.triggers.length} exit ${v.triggers.length === 1 ? "trigger" : "triggers"}` : null];
  return parts.filter(Boolean).join(", ");
}

function choiceItems(t: Turn): string[] {
  const v = turnView(t);
  const sizeWord = t.agent === "risk" ? "Accepts at most" : "Size";
  return [
    v.size !== null ? `${sizeWord} ${formatFrac(v.size)} of the fund` : null,
    v.conviction !== null ? `Conviction ${formatFrac(v.conviction)}` : null,
    v.reviewDays !== null ? `Review in ${v.reviewDays} days` : null,
    ...v.triggers.map((x: Trigger) => triggerText(x)),
  ].filter((s): s is string => s !== null);
}

// ---------------------------------------------------------------------------------------------
// The transcript's words

const VERB: Record<S["TradeAction"], string> = { buy: "buy", add: "add to", trim: "trim", sell: "sell" };

/** The opening question: "Should the fund buy ADBE?". */
export const question = (d: Debate) => `Should the fund ${VERB[d.proposal.action]} ${d.ticker}?`;

/** What a turn did, as the message's lead: "Analyst proposes", "Risk manager accepts up to 5.0%". */
export function turnTitle(t: Turn, nth: number): string {
  if (t.agent === "analyst") return nth > 0 ? "Analyst revises" : "Analyst proposes";
  return ROLE_LABEL[t.agent];
}

/** "18:00 ET" from a stored timestamp. */
export const timeEt = (iso: string) => formatDateTimeEt(iso).slice(11);

/** The receipt that joins the transcript after your decision. */
export function receipt(d: Debate): string | null {
  const x = d.decision;
  if (!x) return null;
  if (x.outcome === "reject") return "Rejected. Nothing was ordered.";
  const size = x.size !== null ? formatFrac(x.size) : "the checked size";
  return `Approved ${size}. Fills at the next close.`;
}

// ---------------------------------------------------------------------------------------------
// The side panel

export type Gauge = { limit: string; sentence: string; passed: boolean; fill: number | null; mark: number | null };

// How a limit reads as a bar: a ceiling fills toward its mark at the end; a floor marks where it sits.
const CEILING = new Set(["single_name", "sector", "order_vs_adv", "daily_turnover"]);
const FLOOR = new Set(["cash_floor"]);
const clamp01 = (x: number) => Math.min(1, Math.max(0, x));

/** The mandate at the checked size, from the latest check: one bar per limit that has a scale. */
export function gauges(c: Check): Gauge[] {
  return c.results.map((r) => {
    const base = { limit: r.limit, sentence: r.sentence, passed: r.passed };
    if (r.value === null || r.threshold === null || r.threshold === 0) return { ...base, fill: null, mark: null };
    if (CEILING.has(r.limit)) return { ...base, fill: clamp01(r.value / r.threshold), mark: 1 };
    if (FLOOR.has(r.limit)) return { ...base, fill: clamp01(r.value), mark: clamp01(r.threshold) };
    return { ...base, fill: null, mark: null };
  });
}

/** The check the side panel shows: the latest one. */
export const latestCheck = (d: Debate): Check | null => {
  const order: S["LimitStage"][] = ["decision", "revision", "proposal"];
  for (const s of order) {
    const c = d.checks.find((x) => x.stage === s);
    if (c) return c;
  }
  return null;
};

/** The run in facts the record holds: turns, checks, and how long the agents took. */
export function runFacts(d: Debate): { turns: number; checks: number; seconds: number | null } {
  const times = d.turns.map((t) => Date.parse(t.created_at)).filter(Number.isFinite);
  const start = Date.parse(d.proposal.created_at);
  const last = times.length ? Math.max(...times) : NaN;
  const seconds = Number.isFinite(start) && Number.isFinite(last) && last >= start ? Math.round((last - start) / 1000) : null;
  return { turns: d.turns.length, checks: d.checks.length, seconds };
}

/** The size a decision may take: up to the checked size, starting at the portfolio manager's. */
export function decisionTerms(d: Debate): { start: number; max: number } | null {
  const { pmSize, checked } = terms(d);
  if (checked === null || checked <= 0) return null;
  return { start: pmSize ?? checked, max: checked };
}

// ---------------------------------------------------------------------------------------------
// The debates list

export type DayGroup<T> = { label: string; items: T[] };

/** Debates grouped by their New York day, newest first: "Today", "Yesterday", then "3 Dec". */
export function byDay<T extends { created_at: string }>(items: readonly T[], now: Date = new Date()): DayGroup<T>[] {
  const day = (iso: string) => formatDateEt(iso);
  const today = day(now.toISOString());
  const yesterday = day(new Date(now.getTime() - 86_400_000).toISOString());
  const sorted = [...items].sort((a, b) => b.created_at.localeCompare(a.created_at));
  const groups: DayGroup<T>[] = [];
  for (const it of sorted) {
    const k = day(it.created_at);
    const label = k === today ? "Today" : k === yesterday ? "Yesterday" : dayLabel(k);
    const last = groups.at(-1);
    if (last && last.label === label) last.items.push(it);
    else groups.push({ label, items: [it] });
  }
  return groups;
}

const MONTH = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
function dayLabel(ymd: string): string {
  const [y, m, d] = ymd.split("-").map(Number);
  return y && m && d ? `${d} ${MONTH[m - 1]} ${y}` : ymd;
}
