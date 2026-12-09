import { describe, expect, it } from "vitest";
import roomJson from "../../../mocks/room.json";
import reportsJson from "../../../mocks/room_reports.json";
import type { components } from "@/lib/api/types";
import { byDay, checkedAt, decisionTerms, eventsOf, figuresIn, figuresWritten, gauges, plan, receipt, replayAt, runFacts, toolRows, workingLine, type PlanStep, type Report } from "./session";
import type { Debate } from "@/lib/room";

type S = components["schemas"];
const room = roomJson as unknown as { debate: Record<string, S["DebateResponse"]> };
const reports = reportsJson as unknown as Record<string, S["ResearchResponse"]>;
const ADBE = room.debate["0000000000000000000000003b9aca05"]!.debate;
const SYN = room.debate["00000000000000000000000000000062"]!.debate;
const reportOf = (d: Debate): Report => reports[d.proposal.report_id!]!.report!;

const states = (steps: PlanStep[]) => Object.fromEntries(steps.map((s) => [s.key, s.state]));

describe("events and replay", () => {
  it("lists turns and checks in the order they happened, then where the debate ended", () => {
    const ev = eventsOf(ADBE);
    expect(ev.map((e) => (e.kind === "turn" ? `turn:${e.turn!.agent}` : e.kind === "check" ? `check:${e.check!.stage}` : `${e.kind}:${e.status ?? ""}`))).toEqual([
      "turn:analyst",
      "check:proposal",
      "turn:risk",
      "turn:analyst",
      "check:revision",
      "turn:pm",
      "status:awaiting_decision",
    ]);
  });

  it("replays from nothing to the stored record, a whole turn at a time", () => {
    const n = eventsOf(ADBE).length;
    expect(replayAt(ADBE, 0)).toMatchObject({ turns: [], checks: [], status: "running", decision: null });
    expect(replayAt(ADBE, 3).turns.map((t) => t.agent)).toEqual(["analyst", "risk"]);
    expect(replayAt(ADBE, 3).checks).toHaveLength(1);
    expect(replayAt(ADBE, n - 1).status).toBe("running");
    expect(replayAt(ADBE, n)).toBe(ADBE);
  });

  it("puts a decision after its decision-time check", () => {
    const decided: Debate = {
      ...ADBE,
      status: "decided",
      checks: [...ADBE.checks, { ...ADBE.checks[1]!, stage: "decision" }],
      decision: { mode: "human", actor: "you", outcome: "approve", size: 0.05, reason: null, exit_triggers: [], created_at: ADBE.created_at },
    };
    const kinds = eventsOf(decided).map((e) => e.kind + (e.check ? `:${e.check.stage}` : ""));
    expect(kinds.slice(-3)).toEqual(["check:decision", "decision", "status"]);
    expect(receipt(decided)).toBe("Approved 5.0%. Fills at the next close.");
  });
});

describe("plan", () => {
  it("ticks every step of a debate waiting for you, with your decision current", () => {
    expect(states(plan(ADBE))).toEqual({
      propose: "done",
      "check-proposal": "done",
      risk: "done",
      revise: "done",
      "check-revision": "done",
      pm: "done",
      decide: "current",
      "check-decision": "pending",
    });
  });

  it("marks the step that's running and says who is working", () => {
    const at = replayAt(ADBE, 2); // the proposal and its check are in; the risk manager is next
    expect(plan(at).find((s) => s.state === "current")?.key).toBe("risk");
    expect(workingLine(at)).toBe("Risk manager is reading…");
    expect(workingLine(ADBE)).toBeNull();
  });

  it("shows a revision the analyst didn't need as skipped, not missing", () => {
    const noRevision: Debate = { ...ADBE, turns: ADBE.turns.filter((t) => t.order !== 3), checks: ADBE.checks.filter((c) => c.stage !== "revision") };
    const s = states(plan(noRevision));
    expect(s.revise).toBe("skipped");
    expect(s["check-revision"]).toBe("skipped");
    expect(s.pm).toBe("done");
    expect(plan(noRevision).find((x) => x.key === "revise")?.note).toBe("Not needed");
  });

  it("stops at a withheld turn: the step fails and everything after it stops", () => {
    const withheld: Debate = {
      ...ADBE,
      status: "withheld",
      turns: [ADBE.turns[0]!, { ...ADBE.turns[1]!, output: null, grounded: false, withheld: true }],
      checks: [ADBE.checks[0]!],
    };
    const s = states(plan(withheld));
    expect(s.risk).toBe("failed");
    expect(s.revise).toBe("stopped");
    expect(s.decide).toBe("stopped");
    expect(plan(withheld).find((x) => x.key === "risk")?.note).toBe("Withheld");
  });

  it("stops at a proposal no size can pass", () => {
    const blocked: Debate = { ...ADBE, status: "blocked", turns: [ADBE.turns[0]!], checks: [{ ...ADBE.checks[0]!, passed: false, max_size: 0 }] };
    const s = states(plan(blocked));
    expect(s["check-proposal"]).toBe("failed");
    expect(s.risk).toBe("stopped");
  });

  it("skips the revision as soon as the risk manager accepts the checked size, and says the PM is next", () => {
    const [analyst, risk] = ADBE.turns;
    const accepted = { ...risk!, output: { ...risk!.output, size: 0.07 } };
    const running: Debate = { ...ADBE, status: "running", turns: [analyst!, accepted], checks: [ADBE.checks[0]!] };
    const s = states(plan(running));
    expect(s.revise).toBe("skipped");
    expect(s["check-revision"]).toBe("skipped");
    expect(s.pm).toBe("current");
    expect(workingLine(running)).toBe("Portfolio manager is reading…");
  });

  it("stops at a check at decision time that blocks the trade: nothing ordered", () => {
    const block = { ...ADBE.checks[1]!, stage: "decision" as const, passed: false, max_size: 0 };
    const blocked: Debate = { ...ADBE, status: "blocked", checks: [...ADBE.checks, block], decision: null };
    const steps = plan(blocked);
    expect(states(steps).decide).toBe("done");
    expect(states(steps)["check-decision"]).toBe("failed");
    expect(steps.find((x) => x.key === "check-decision")?.note).toBe("Blocked: nothing ordered");
  });

  it("skips the decision-time check after a rejection", () => {
    const rejected: Debate = { ...ADBE, status: "decided", decision: { mode: "human", actor: "you", outcome: "reject", size: null, reason: null, exit_triggers: [], created_at: ADBE.created_at } };
    const s = states(plan(rejected));
    expect(s.decide).toBe("done");
    expect(s["check-decision"]).toBe("skipped");
  });
});

describe("tool rows", () => {
  it("opens the analyst's cited claims down to their accessions", () => {
    const rows = toolRows(ADBE.turns[0]!, ADBE, reportOf(ADBE));
    const read = rows.find((r) => r.kind === "read");
    expect(read?.label).toBe("Read research report a80fa8f5 · 13 claims cited");
    if (read?.kind !== "read") throw new Error("no read row");
    expect(read.figures).toHaveLength(13);
    const roic = read.figures.find((f) => f.claim.key === "metric.roic");
    expect(roic?.text).toBe("63.5%");
    expect(roic?.claim.accession).toBe("0000796343-26-000156");
  });

  it("finds the report's figures in a turn's text, by the report's own formatting", () => {
    const report = reportOf(ADBE);
    const { found } = figuresIn("Adobe trades at a P/E (TTM) of 11.6x against a peer median of 32.8x; ROIC is 63.5%.", report.claims);
    expect(found.map((f) => f.text)).toEqual(["11.6x", "32.8x", "63.5%"]);
    expect(found.find((f) => f.text === "63.5%")?.claim.accession).toBe("0000796343-26-000156");
    expect(figuresWritten("down 32.5% over 12 months, due in 53 d, $10.6B and −6.6%")).toEqual(["32.5%", "53 d", "$10.6B", "−6.6%"]);
  });

  it("gives the risk manager, who cites no keys, a row of the figures its text uses", () => {
    const rows = toolRows(ADBE.turns[1]!, ADBE, reportOf(ADBE));
    const figs = rows.find((r) => r.kind === "figures");
    if (figs?.kind !== "figures") throw new Error("no figures row");
    expect(figs.figures.map((f) => f.text)).toContain("42.2%");
    expect(figs.label).toMatch(/^Figures in its text · \d+ of \d+ found in the report$/);
  });

  it("labels a turn's sizes and triggers as its choices, and says it was grounded", () => {
    const rows = toolRows(ADBE.turns[0]!, ADBE, reportOf(ADBE));
    const choices = rows.find((r) => r.kind === "choices");
    expect(choices?.label).toBe("Its choices · size 7.0%, conviction 55.0%, 3 exit triggers");
    if (choices?.kind !== "choices") throw new Error("no choices row");
    expect(choices.items).toContain("Sell if it falls 20.0% from cost");
    expect(rows.at(-1)).toMatchObject({ kind: "grounding", grounded: true, label: "Grounded · every figure in its text traced" });
    expect(JSON.stringify(rows)).not.toMatch(/claude-|stress/i);
  });

  it("shows a withheld turn as one row that says a figure could not be traced", () => {
    const rows = toolRows({ ...ADBE.turns[1]!, output: null, withheld: true, grounded: false }, ADBE, reportOf(ADBE));
    expect(rows).toEqual([expect.objectContaining({ kind: "grounding", grounded: false, label: "Withheld · a figure could not be traced" })]);
  });

  it("still works without the report: cited claims by key, no figures row", () => {
    const rows = toolRows(SYN.turns[0]!, SYN, null);
    expect(rows.map((r) => r.kind)).toEqual(["read", "choices", "grounding"]);
  });
});

describe("figures that more than one claim formats the same", () => {
  it("takes today's figure over a line item's sign or a past year's", () => {
    const report = reportOf(ADBE);
    // 12.0% is revenue growth (+12.0%) and, sign left out, accruals (−12.0%); 39.1% is the price's
    // distance below its 52-week high (−39.1%, no filing) and, rounded, ROIC in FY2022 (39.1%).
    const { found } = figuresIn("Revenue up 12.0%, and the shares sit 39.1% below their 52-week high.", report.claims);
    expect(found.map((f) => f.claim.key)).toEqual(["metric.revenue_growth_yoy", "metric.pct_from_52w_high"]);
    expect(found[1]!.claim.accession).toBeNull();
  });

  it("takes a claim the turn cites before any other with the same figure", () => {
    const report = reportOf(ADBE);
    const { found } = figuresIn("ROIC was 39.1% in fiscal 2022.", report.claims, new Set(["history.roic.fy.2022-12-02"]));
    expect(found[0]!.claim.key).toBe("history.roic.fy.2022-12-02");
  });

  it("matches every figure in the recorded ADBE turns to its claim, none to a past year by accident", () => {
    for (const t of ADBE.turns) {
      const figs = toolRows(t, ADBE, reportOf(ADBE)).find((r) => r.kind === "figures");
      if (figs?.kind !== "figures") continue;
      expect(figs.figures.filter((f) => f.claim.key.startsWith("history.")).map((f) => f.text)).toEqual([]);
    }
  });
});

describe("decision terms (the engine's range)", () => {
  const withSizes = (current: number, asked: number, check: { passed: boolean; max_size: number }, pm: { size: number | null; outcome: string } | null): Debate => {
    const [a0, risk, , p] = ADBE.turns;
    const turns = [{ ...a0!, output: { ...a0!.output, size: asked } }, risk!];
    if (pm) turns.push({ ...p!, output: { ...p!.output, size: pm.size, outcome: pm.outcome } });
    return { ...ADBE, proposal: { ...ADBE.proposal, size: current }, turns, checks: [{ ...ADBE.checks[0]!, ...check }] };
  };

  it("buys from nothing up to the checked size, starting at the PM's", () => {
    expect(decisionTerms(ADBE)).toMatchObject({ current: 0, checked: 0.05, pm: 0.05, pmRejected: false, lo: 0.0025, hi: 0.05, start: 0.05 });
  });

  it("adds from the current weight, never below it", () => {
    const t = decisionTerms(withSizes(0.03, 0.05, { passed: true, max_size: 0.15 }, { size: 0.04, outcome: "approve" }))!;
    expect([t.lo, t.hi, t.start]).toEqual([0.0325, 0.05, 0.04]);
  });

  it("trims down toward the checked size", () => {
    const t = decisionTerms(withSizes(0.06, 0.02, { passed: true, max_size: 0.15 }, { size: 0.03, outcome: "approve" }))!;
    expect(t.checked).toBe(0.02);
    expect(t.lo).toBe(0.02);
    expect(t.hi).toBeCloseTo(0.0575);
    expect(t.start).toBe(0.03);
  });

  it("sells to nothing: a size of zero still trades", () => {
    const t = decisionTerms(withSizes(0.04, 0, { passed: true, max_size: 0.15 }, { size: 0, outcome: "approve" }));
    expect(t).toMatchObject({ checked: 0, lo: 0, start: 0 });
  });

  it("uses the cut size when a check cut the proposal, and never offers more", () => {
    const t = decisionTerms(withSizes(0, 0.04, { passed: false, max_size: 0.025 }, { size: 0.04, outcome: "approve" }))!;
    expect([t.checked, t.hi, t.pm]).toEqual([0.025, 0.025, 0.025]);
  });

  it("keeps a checked size under one step: the only size that trades, never above it", () => {
    const t = decisionTerms(withSizes(0, 0.001, { passed: true, max_size: 0.15 }, null))!;
    expect([t.lo, t.hi, t.start]).toEqual([0.001, 0.001, 0.001]);
  });

  it("says when the PM rejected, and starts at the checked size", () => {
    expect(decisionTerms(withSizes(0, 0.05, { passed: true, max_size: 0.15 }, { size: null, outcome: "reject" }))).toMatchObject({ pmRejected: true, pm: null, start: 0.05 });
  });

  it("has no terms when nothing would trade", () => {
    expect(decisionTerms(withSizes(0.03, 0.05, { passed: false, max_size: 0.03 }, null))).toBeNull();
  });
});

describe("side panel and list", () => {
  it("draws a bar for limits with a scale and leaves the rest as sentences", () => {
    const g = gauges(ADBE.checks[1]!);
    expect(g.find((x) => x.limit === "single_name")).toMatchObject({ mark: 1 });
    expect(g.find((x) => x.limit === "single_name")!.fill).toBeCloseTo(0.05 / 0.15, 3);
    expect(g.find((x) => x.limit === "cash_floor")).toMatchObject({ mark: 0.05 });
    expect(g.find((x) => x.limit === "no_shorts")).toMatchObject({ fill: null, mark: null });
  });

  it("says the size each check was taken at; none for a decision the check cut", () => {
    expect(checkedAt(ADBE, ADBE.checks[0]!)).toBe(0.07);
    expect(checkedAt(ADBE, ADBE.checks[1]!)).toBe(0.05);
    const cut: Debate = { ...ADBE, status: "decided", decision: { mode: "human", actor: "you", outcome: "resize", size: 0.03, reason: null, exit_triggers: [], created_at: ADBE.created_at } };
    expect(checkedAt(cut, { ...ADBE.checks[1]!, stage: "decision" })).toBeNull();
    expect(receipt(cut)).toBe("Approved, cut to 3.0% by the limit check at decision time. Fills at the next close.");
  });

  it("states the run from the record: turns, checks and seconds", () => {
    expect(runFacts(ADBE)).toEqual({ turns: 4, checks: 2, seconds: 7 });
  });

  it("groups debates by New York day, newest first", () => {
    const now = new Date("2026-12-08T15:00:00Z");
    const g = byDay([{ created_at: "2026-12-05T12:00:11Z" }, { created_at: "2026-12-08T14:00:00Z" }, { created_at: "2026-12-07T23:00:05Z" }], now);
    expect(g.map((x) => x.label)).toEqual(["Today", "Yesterday", "5 Dec 2026"]);
  });
});
