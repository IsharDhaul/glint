// The agent room as a session (WT-60): the pure part. A debate becomes the list of events the
// stream would send, a replay is that list cut short, the plan is a checklist read from what has
// arrived, and each turn's tool rows are built from what it stored (its cited claims, its own
// choices, its grounding) and the report it read. Nothing here decides or computes a figure: it
// arranges what the API returns, and finds the report's own figures in a turn's text.

import type { components } from "@/lib/api/types";
import { formatDateEt, formatDateTimeEt, formatFrac } from "@/lib/format";
import { type Claim, claimValue } from "@/lib/research";
import { type Check, type Debate, ROLE_LABEL, timeline, type Trigger, triggerText, type Turn, turnView } from "@/lib/room";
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

/** The engine's size tolerance (glint.agents.roles.SIZE_TOLERANCE). */
const TOL = 1e-9;

/** The size a check lets through (glint.agents.debate.checked_size): the size itself if every limit
 * passed, else the largest passing size. */
export const checkedSize = (c: Check, size: number) => (c.passed ? size : c.max_size);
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
  const current = d.proposal.size;
  // The engine revises only when the risk manager accepts a size other than the checked one.
  const risk = turnFor.risk;
  const firstCheck = checkFor["check-proposal"];
  const firstSize = analysts[0] ? turnView(analysts[0]).size : null;
  const riskSize = risk ? turnView(risk).size : null;
  const noRevision = !!risk && !turnFor.revise && firstCheck !== undefined && firstSize !== null && riskSize !== null && Math.abs(riskSize - checkedSize(firstCheck, firstSize)) <= TOL;
  const steps: PlanStep[] = [];
  let stopped = false;
  for (const { key, label: name } of PLAN) {
    const label = key === "propose" && d.kind === "review" ? "Analyst reviews" : name;
    const t = turnFor[key];
    const c = checkFor[key];
    let state: PlanState = "pending";
    let note: string | null = null;
    if (stopped) state = "stopped";
    else if (t) {
      state = t.withheld || !t.output ? "failed" : "done";
      if (state === "failed") note = "Withheld";
    } else if (c) {
      // The engine's no_trade: a check that fails and lets nothing past the current weight. At
      // decision time, a check that leaves the debate blocked stopped the trade.
      const blocked = (!c.passed && Math.abs(c.max_size - current) <= TOL) || (c.stage === "decision" && d.status === "blocked" && !d.decision);
      state = blocked ? "failed" : "done";
      if (blocked) note = c.stage === "decision" ? "Blocked: nothing ordered" : "No size passes";
      else if (!c.passed) note = `Cut to ${formatFrac(c.max_size)}`;
    } else if (key === "decide" && d.decision) {
      state = "done";
      note = d.decision.outcome === "reject" ? "Rejected" : d.decision.size !== null ? formatFrac(d.decision.size) : null;
    } else if (key === "decide" && checkFor["check-decision"]) {
      state = "done"; // you decided; the check at decision time answered
      note = "Sent";
    } else if ((key === "revise" || key === "check-revision") && turnFor.risk && !turnFor.revise && (turnFor.pm || movedOn || noRevision)) {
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
  // A debate that ended with no action (WT-64), a hold in a review (WT-66): the turn that ended it
  // is the last step taken, and nothing after it ran.
  if (d.status === "no_action") {
    const ender = [...d.turns].sort((a, b) => b.order - a.order).find((t) => t.no_action);
    const key = ender ? (Object.keys(turnFor) as PlanKey[]).find((k) => turnFor[k] === ender) : undefined;
    const at = key ? steps.findIndex((s) => s.key === key) : -1;
    if (at >= 0) steps[at]!.note = d.kind === "review" ? "Held" : "No action";
    for (const s of steps.slice(at + 1)) if (s.state === "pending") s.state = "stopped";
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

// Which claim a written figure is, when more than one claim formats the same: the current figure
// (a metric, a comparison, a valuation, a dated catalyst) before a line item, and both before a
// past year's history, because a turn's prose argues from today's figures.
const KIND_RANK: Record<string, number> = { metric: 0, comps: 0, dcf: 0, catalyst: 0, flag: 1, line: 2, history: 3 };
const kindRank = (c: Claim) => KIND_RANK[c.key.split(".")[0] ?? ""] ?? 2;

/**
 * The report's claims that a turn's text writes, matched by value on the report's own formatting.
 * When claims share a figure, the one this turn cites wins, then the current figure over a line
 * item or a past year (KIND_RANK), then the exact sign over a sign the text leaves out ("down 32.5%"
 * writes −32.5% as 32.5%), then one with a filing. A match is by value, so the row says so.
 */
export function figuresIn(text: string, claims: readonly Claim[], cited: ReadonlySet<string> = new Set()): { found: Figure[]; unmatched: string[] } {
  const candidates = new Map<string, { c: Claim; exact: boolean }[]>();
  const add = (k: string, c: Claim, exact: boolean) => candidates.set(k, [...(candidates.get(k) ?? []), { c, exact }]);
  for (const c of claims) {
    const t = norm(claimValue(c));
    add(t, c, true);
    if (t.startsWith("-")) add(t.slice(1), c, false);
  }
  const score = ({ c, exact }: { c: Claim; exact: boolean }) => [cited.has(c.key) ? 0 : 1, kindRank(c), exact ? 0 : 1, c.accession ? 0 : 1];
  const before = (a: number[], b: number[]) => {
    for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return a[i]! - b[i]!;
    return 0;
  };
  const found: Figure[] = [];
  const unmatched: string[] = [];
  const used = new Set<string>();
  for (const w of figuresWritten(text)) {
    const options = candidates.get(norm(w));
    if (!options) {
      unmatched.push(w);
      continue;
    }
    const best = [...options].sort((a, b) => before(score(a), score(b)))[0]!.c;
    if (!used.has(best.id)) {
      used.add(best.id);
      found.push({ claim: best, text: claimValue(best) });
    }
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
    const { found, unmatched } = figuresIn(text, claims, new Set(v.cited));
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
            : "Each matches a claim in the report by value, as the report formats it; where two claims share a figure, the one it cites or today's figure is shown.",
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

const VERB: Record<S["ProposalAction"], string> = { buy: "buy", add: "add to", trim: "trim", sell: "sell", hold: "keep holding" };

/** The opening question: "Should the fund buy ADBE?". */
export const question = (d: Debate) => `Should the fund ${VERB[d.proposal.action]} ${d.ticker}?`;

/** What a turn did, as the message's lead: "Analyst proposes", "Risk manager accepts up to 5.0%". */
export function turnTitle(t: Turn, nth: number, kind?: S["DebateKind"]): string {
  if (t.agent === "analyst") return nth > 0 ? "Analyst revises" : kind === "review" ? "Analyst reviews" : "Analyst proposes";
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
  // "resize": you approved, and the check at decision time cut the size (glint.agents.debate.decide).
  if (x.outcome === "resize") return `Approved, cut to ${size} by the limit check at decision time. Fills at the next close.`;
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

/** Your decision's terms, as the engine sets them (glint.agents.debate.terms and decide). */
export type Terms = {
  /** The fund's weight in the name now (the proposal's size). */
  current: number;
  /** The latest proposal, as its check let it through. */
  checked: number;
  /** The portfolio manager's size, inside the range; null when it rejected the trade. */
  pm: number | null;
  pmRejected: boolean;
  /** The sizes you may choose: strictly past the current weight, up to the checked size. */
  lo: number;
  hi: number;
  start: number;
};

/** The slider's step: a quarter of a percent. */
export const SIZE_STEP = 0.0025;

/**
 * What a decision may be (brief step 6). The engine takes any size between the current weight and
 * the checked size, other than the current weight itself; a buy or an add moves up, a trim or a
 * sell moves down. Null when no size would trade (the checked size is the current weight).
 */
export function decisionTerms(d: Debate): Terms | null {
  const turns = [...d.turns].sort((a, b) => a.order - b.order);
  const analyst = turns.filter((t) => t.agent === "analyst" && t.output).at(-1);
  const last = d.checks.filter((c) => c.stage === "proposal" || c.stage === "revision").at(-1);
  const asked = analyst ? turnView(analyst).size : null;
  if (!last || asked === null) return null;
  const current = d.proposal.size;
  const checked = checkedSize(last, asked);
  if (Math.abs(checked - current) <= TOL) return null;
  const up = checked > current;
  const [lo, hi] = up ? [Math.min(current + SIZE_STEP, checked), checked] : [checked, Math.max(current - SIZE_STEP, checked)];
  const pmTurn = turns.filter((t) => t.agent === "pm" && t.output).at(-1);
  const pmView = pmTurn ? turnView(pmTurn) : null;
  const pmRejected = pmView?.outcome === "reject";
  const pm = pmView && !pmRejected && pmView.size !== null ? Math.min(Math.max(pmView.size, Math.min(current, checked)), Math.max(current, checked)) : null;
  const start = pm !== null && Math.abs(pm - current) > TOL ? pm : checked;
  return { current, checked, pm, pmRejected, lo, hi, start };
}

/** The size a check was taken at: the proposal's, the revision's, or the one you chose. */
export function checkedAt(d: Debate, c: Check): number | null {
  const analysts = [...d.turns].sort((a, b) => a.order - b.order).filter((t) => t.agent === "analyst");
  if (c.stage === "proposal") return analysts[0] ? turnView(analysts[0]).size : null;
  if (c.stage === "revision") return analysts[1] ? turnView(analysts[1]).size : null;
  // After a cut ("resize") the stored size is the cut one, not the size that was checked.
  return d.decision?.outcome === "approve" ? d.decision.size : null;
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
