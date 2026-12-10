// The agent room in mock mode (WT-48, WT-54, WT-60, WT-69). Everything here comes from the engine's
// own recordings: web/mocks/room.json, hand-built by WT-69 from replayed debates (never regenerated
// from the synthetic build: docs/decisions/WT-69.md): the synthetic suite debate and the first
// live debate (ADBE) as stored before WT-64, both waiting for a decision; ADBE again under
// WT-64's prompt, forced to no action; the suite company's own no action; and WT-66's two
// recorded holding reviews of ADBE, a hold and a trim waiting for a decision. The two reports
// they read are web/mocks/room_reports.json (web/scripts/room-reports.py). Two more debates are
// planted by cutting the suite debate short, so no turn here says anything a recorded turn didn't:
// - a withheld one: the risk manager's turn failed grounding twice, so the debate stopped there;
// - a running one whose connection drops on its second read, to show "Reconnect".
// One more, served by id and not listed (room.json `decided`): the live debate approved through
// the engine, so it carries the paper broker's order and fill session (DECIDED_ID).
// A decision made in mock mode lives in this tab's memory only: nothing is ordered anywhere.

import { decisionTerms } from "@/components/room/session";
import type { components } from "@/lib/api/types";
import { formatFrac } from "@/lib/format";

type S = components["schemas"];
type RoomMock = { debates: S["DebateListResponse"]; debate: Record<string, S["DebateResponse"]>; decided: Record<string, S["DebateResponse"]> };

export const SUITE_ID = "00000000000000000000000000000062";
export const LIVE_ID = "0000000000000000000000003b9aca05";
export const WITHHELD_ID = "00000000000000000000000000000063";
export const RUNNING_ID = "00000000000000000000000000000064";
export const DECIDED_ID = "00000000000000000000000077359405";

const load = async () => (await import("../../mocks/room.json")).default as unknown as RoomMock;

function planted(room: RoomMock): Record<string, S["DebateResponse"]> {
  const suite = room.debate[SUITE_ID]!;
  const d = suite.debate;
  const turns = [...d.turns].sort((a, b) => a.order - b.order);
  const proposal = d.checks.find((c) => c.stage === "proposal")!;
  const as = (id: string, debate: Partial<S["Debate"]>): S["DebateResponse"] => ({ ...suite, debate: { ...d, id, proposal: { ...d.proposal, id }, ...debate } });
  return {
    [WITHHELD_ID]: as(WITHHELD_ID, {
      status: "withheld",
      turns: [turns[0]!, { ...turns[1]!, output: null, grounded: false, withheld: true }],
      checks: [proposal],
    }),
    [RUNNING_ID]: as(RUNNING_ID, { status: "running", turns: [turns[0]!], checks: [proposal] }),
  };
}

/** Decisions taken in this tab, and how often the running debate has been read. Cleared on reload. */
const decided = new Map<string, S["DebateResponse"]>();
let runningReads = 0;

/** Every debate the mock holds, newest first, with this tab's decisions applied. */
export async function listDebates(): Promise<S["DebateListResponse"]> {
  const room = await load();
  const all = { ...room.debate, ...planted(room) };
  const debates = Object.values(all)
    // The running debate has finished once its third read has answered (getDebate).
    .map(({ debate: x }) => ({ id: x.id, ticker: x.ticker, status: decided.get(x.id)?.debate.status ?? (x.id === RUNNING_ID && runningReads > 2 ? "awaiting_decision" : x.status), created_at: x.created_at, kind: x.kind ?? "proposal" }))
    .sort((a, b) => b.created_at.localeCompare(a.created_at) || a.id.localeCompare(b.id));
  return { ...room.debates, debates };
}

/**
 * One debate. The running one answers its first read with the opening turn, drops the connection
 * on the second (a network error, as a dropped stream looks to the page), and from the third on
 * has finished: the suite debate's whole record, waiting for a decision.
 */
export async function getDebate(id: string): Promise<S["DebateResponse"] | "dropped" | null> {
  const room = await load();
  if (decided.has(id)) return decided.get(id)!;
  if (id === RUNNING_ID) {
    runningReads += 1;
    if (runningReads === 2) return "dropped";
    if (runningReads > 2) {
      const done = room.debate[SUITE_ID]!;
      return { ...done, debate: { ...done.debate, id, proposal: { ...done.debate.proposal, id } } };
    }
  }
  return room.debate[id] ?? room.decided[id] ?? planted(room)[id] ?? null;
}

// The limits whose value moves with the size, and which way (the engine's checker, glint.fund).
const WITH_SIZE = new Set(["single_name", "sector", "daily_turnover", "no_shorts"]);
const AGAINST_SIZE = new Set(["cash_floor"]);

/**
 * The decision-time limit check (principle 11), as the engine would record it in mock mode's
 * frozen fund: the latest check's results at the size you chose. Values that move with the size
 * move by the difference; the engine's sentences are kept, with that one figure rewritten.
 */
export function decisionCheck(latest: S["LimitCheck"], checked: number, chosen: number): S["LimitCheck"] {
  const delta = chosen - checked;
  const results = latest.results.map((r) => {
    if (r.value === null) return r;
    const value = WITH_SIZE.has(r.limit) ? r.value + delta : AGAINST_SIZE.has(r.limit) ? r.value - delta : r.limit === "order_vs_adv" && checked > 0 ? (r.value * chosen) / checked : r.value;
    if (value === r.value) return r;
    const was = formatFrac(r.value);
    const sentence = r.sentence.includes(was) ? r.sentence.replace(was, formatFrac(value)) : r.sentence;
    return { ...r, value, sentence };
  });
  return { ...latest, stage: "decision", results };
}

/** Your decision, by the engine's rules: approve up to the checked size, or reject. */
export async function decide(id: string, body: S["DecisionRequest"]): Promise<S["DecisionResponse"] | { status: 404 | 422; message: string }> {
  const hit = await getDebate(id);
  if (!hit || hit === "dropped") return { status: 404, message: `No debate '${id}'` };
  if (hit.debate.status !== "awaiting_decision") return { status: 422, message: "This debate isn't waiting for a decision." };
  // The engine's terms (glint.agents.debate.terms and decide): any size between the current weight
  // and the checked size, other than the current weight; the PM's size when you give none, and a
  // size of your own when the PM rejected.
  const turns = [...hit.debate.turns].sort((a, b) => a.order - b.order);
  const check = hit.debate.checks.filter((c) => c.stage !== "decision").at(-1);
  const t = decisionTerms(hit.debate);
  if (!t) return { status: 422, message: "No size would trade: start a new debate." };
  if (body.outcome === "approve" && body.size == null && t.pmRejected) return { status: 422, message: "The PM rejected the trade: give a size to approve it anyway" };
  const asked = body.size ?? t.pm ?? t.checked;
  const [lo, hi] = [Math.min(t.current, t.checked), Math.max(t.current, t.checked)];
  if (body.outcome === "approve" && (asked < lo - 1e-9 || asked > hi + 1e-9 || Math.abs(asked - t.current) <= 1e-9))
    return { status: 422, message: "The size must lie between the current weight and the checked size, and not equal the current weight." };
  const checked = t.checked;
  const triggers = (turns.filter((t) => t.agent === "pm").at(-1)?.output?.exit_triggers ?? []) as { kind: string; threshold: number }[];
  const reject = body.outcome === "reject";
  const last = turns.at(-1)?.created_at ?? hit.debate.created_at;
  const next: S["DecisionResponse"] = {
    ...hit,
    debate: {
      ...hit.debate,
      status: "decided",
      // A rejection orders nothing, so the engine checks nothing at decision time.
      checks: reject || !check ? hit.debate.checks : [...hit.debate.checks, decisionCheck(check, checked, asked)],
      decision: {
        mode: "human",
        actor: "you",
        // The engine records "resize" only when the check at decision time cuts the size; the
        // mock's check never does, so any size you choose is an approval.
        outcome: reject ? "reject" : "approve",
        size: reject ? null : asked,
        reason: body.reason ?? null,
        exit_triggers: reject ? [] : triggers.map((t) => `${t.kind}:${t.threshold}`),
        created_at: last,
      },
    },
  };
  decided.set(id, next);
  return next;
}

/** The research report a recorded debate read, by its id. */
export async function roomReport(id: string): Promise<S["ResearchResponse"] | null> {
  const all = (await import("../../mocks/room_reports.json")).default as unknown as Record<string, S["ResearchResponse"]>;
  return all[id] ?? null;
}
