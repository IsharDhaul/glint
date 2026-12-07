import { describe, expect, it } from "vitest";
import ledger from "../../mocks/fund_ledger.json";
import lab from "../../mocks/lab.json";
import room from "../../mocks/room.json";
import type { LedgerEvent } from "./fund";
import { debateSteps, digestDays, opening, writtenSections } from "./lab";
import type { Report } from "./research";
import type { Debate } from "./room";

const report = lab.written_report.report as unknown as Report;
const debate = Object.values(room.debate)[0]!.debate as unknown as Debate;
const events = ledger.events as unknown as LedgerEvent[];

describe("lab helpers", () => {
  it("the recorded report is a model's, grounded, and every section has words", () => {
    expect(report.mode).toBe("full");
    expect(report.grounding).toMatchObject({ passed: true, fallback: false });
    const sections = writtenSections(report);
    expect(sections.map((s) => s.key)).toEqual(["business", "industry", "numbers", "valuation", "bull", "bear", "risks", "catalysts"]);
    for (const s of sections) {
      expect(opening(s).length).toBeGreaterThan(40);
      expect(s.text!.startsWith(opening(s))).toBe(true);
    }
  });

  it("the debate replays every turn and every mandate check, in order", () => {
    const steps = debateSteps(debate);
    expect(steps.filter((s) => s.kind === "turn")).toHaveLength(debate.turns.length);
    expect(steps.filter((s) => s.kind === "check")).toHaveLength(debate.checks.length);
    expect(steps[0]).toMatchObject({ kind: "turn" });
    expect(steps[1]).toMatchObject({ kind: "check" });
  });

  it("digest days are the sessions with an order or a fill, each with its value line", () => {
    const days = digestDays(events);
    const active = new Set(events.filter((e) => e.event_type === "order" || e.event_type === "fill").map((e) => e.session));
    expect(days.map((d) => d.session)).toEqual([...active].sort());
    expect(days.reduce((n, d) => n + d.lines.length, 0)).toBe(events.filter((e) => e.event_type === "order" || e.event_type === "fill").length);
    for (const d of days) expect(d.value).toMatch(/^Fund value \$/);
  });
});
