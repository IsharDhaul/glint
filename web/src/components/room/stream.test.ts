import { describe, expect, it } from "vitest";
import room from "../../../mocks/room.json";
import type { Debate } from "@/lib/room";
import { applyEvent, type RoomEvent, startBlocked } from "./stream";

const entry = (
  room as unknown as { debate: Record<string, { debate: Debate }> }
).debate["00000000000000000000000000000062"];
if (!entry) throw new Error("web/mocks/room.json has no recorded debate");
const recorded = entry.debate;

/** The recorded debate as it looked when it opened: running, nothing stored yet. */
const opening: Debate = {
  ...recorded,
  status: "running",
  turns: [],
  checks: [],
  decision: null,
};

const ev = (e: Omit<RoomEvent, "debate_id">): RoomEvent => ({
  debate_id: recorded.id,
  ...e,
});

/** Every event the stream sends for the recorded debate, in the order it was stored. */
function events(): RoomEvent[] {
  const [a1, risk, a2, pm] = recorded.turns;
  const [c1, c2] = recorded.checks;
  return [
    ev({ kind: "status", status: "running" }),
    ev({ kind: "turn", turn: a1 }),
    ev({ kind: "check", check: c1 }),
    ev({ kind: "turn", turn: risk }),
    ev({ kind: "turn", turn: a2 }),
    ev({ kind: "check", check: c2 }),
    ev({ kind: "turn", turn: pm }),
    ev({ kind: "status", status: "awaiting_decision" }),
  ];
}

describe("applyEvent", () => {
  it("builds the debate the API stores, one event at a time", () => {
    const built = events().reduce(applyEvent, opening);
    expect(built.status).toBe("awaiting_decision");
    expect(built.turns.map((t) => t.order)).toEqual([1, 2, 3, 4]);
    expect(built.checks.map((c) => c.stage)).toEqual(["proposal", "revision"]);
    expect(built).toEqual({ ...recorded, decision: null });
  });

  it("ignores what the stream sends again after it reconnects", () => {
    const once = events().reduce(applyEvent, opening);
    const twice = [...events(), ...events().slice(1, -1)].reduce(applyEvent, opening);
    expect(twice.turns).toHaveLength(4);
    expect(twice.checks).toHaveLength(2);
    // The second pass re-sends no status change, so the debate ends where the first pass did.
    expect(twice).toEqual(once);
  });

  it("puts a late turn in order and leaves an unchanged debate as the same object", () => {
    const [a1, risk] = recorded.turns;
    const d = applyEvent(applyEvent(opening, ev({ kind: "turn", turn: risk })), ev({ kind: "turn", turn: a1 }));
    expect(d.turns.map((t) => t.order)).toEqual([1, 2]);
    expect(applyEvent(d, ev({ kind: "turn", turn: a1 }))).toBe(d);
    expect(applyEvent(d, ev({ kind: "status", status: "running" }))).toBe(d);
    expect(applyEvent(d, ev({ kind: "turn", turn: null }))).toBe(d);
  });

  it("keeps the first decision", () => {
    const decision = {
      mode: "human" as const,
      actor: "me",
      outcome: "approve" as const,
      size: 0.03,
      reason: null,
      exit_triggers: ["stop_loss:-0.15"],
      created_at: "2026-12-07T22:21:21Z",
    };
    const d = applyEvent(opening, ev({ kind: "decision", decision }));
    expect(d.decision).toEqual(decision);
    expect(applyEvent(d, ev({ kind: "decision", decision: { ...decision, size: 0.01 } }))).toBe(d);
  });
});

describe("startBlocked", () => {
  const ready = { model_available: true, spent_usd: 0.11, monthly_budget_usd: 50 };

  it("lets a debate start with a key and budget left, outside mock mode", () => {
    expect(startBlocked(ready, false)).toBeNull();
  });

  it("says why it can't start", () => {
    expect(startBlocked(ready, true)).toMatch(/Mock mode replays one recorded debate/);
    expect(startBlocked({ ...ready, model_available: false }, false)).toMatch(/No model key/);
    expect(startBlocked({ ...ready, spent_usd: 50 }, false)).toMatch(/budget is spent/);
  });
});
