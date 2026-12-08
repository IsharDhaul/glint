// The agent room in mock mode (WT-48, WT-54, WT-60). Everything here comes from the engine's own
// recordings: web/mocks/room.json (the synthetic suite debate and the first live debate, ADBE,
// replayed) and web/mocks/room_reports.json (the two reports they read, from
// web/scripts/room-reports.py). Two more debates are planted by cutting the suite debate short,
// so no turn here says anything a recorded turn didn't:
// - a withheld one: the risk manager's turn failed grounding twice, so the debate stopped there;
// - a running one whose connection drops on its second read, to show "Reconnect".
// A decision made in mock mode lives in this tab's memory only: nothing is ordered anywhere.

import type { components } from "@/lib/api/types";
import { formatFrac } from "@/lib/format";

type S = components["schemas"];
type RoomMock = { debates: S["DebateListResponse"]; debate: Record<string, S["DebateResponse"]> };

export const SUITE_ID = "00000000000000000000000000000062";
export const LIVE_ID = "0000000000000000000000003b9aca05";
export const WITHHELD_ID = "00000000000000000000000000000063";
export const RUNNING_ID = "00000000000000000000000000000064";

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
    .map(({ debate: x }) => ({ id: x.id, ticker: x.ticker, status: decided.get(x.id)?.debate.status ?? x.status, created_at: x.created_at }))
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
  return room.debate[id] ?? planted(room)[id] ?? null;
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
  // Approve at any size up to the checked size (the latest proposal, within every limit); a size
  // under the portfolio manager's is recorded as a resize.
  const turns = [...hit.debate.turns].sort((a, b) => a.order - b.order);
  const size = (agent: S["AgentRole"]) => turns.filter((t) => t.agent === agent).at(-1)?.output?.size as number | undefined;
  const check = hit.debate.checks.filter((c) => c.stage !== "decision").at(-1);
  const checked = Math.min(size("analyst") ?? 0, check?.max_size ?? 0);
  const pm = Math.min(size("pm") ?? checked, checked);
  const asked = body.size ?? pm;
  if (body.outcome === "approve" && asked > checked + 1e-9) return { status: 422, message: "That size is past the checked size." };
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
        outcome: reject ? "reject" : asked < pm - 1e-9 ? "resize" : "approve",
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
