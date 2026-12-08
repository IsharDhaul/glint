import { describe, expect, it } from "vitest";
import room from "../../mocks/room.json";
import {
  citedText,
  type Debate,
  parseTrigger,
  terms,
  timeline,
  triggerText,
  turnHeadline,
  turnView,
} from "./room";

const debate = (Object.values(room.debate)[0] as unknown as { debate: Debate })
  .debate;

describe("agent room helpers", () => {
  it("orders turns and checks as they happened: a check follows each proposal", () => {
    const steps = timeline(debate);
    expect(
      steps.map((s) =>
        s.kind === "turn" ? s.turn.agent : `check:${s.check.stage}`,
      ),
    ).toEqual([
      "analyst",
      "check:proposal",
      "risk",
      "analyst",
      "check:revision",
      "pm",
    ]);
    // Nothing is dropped.
    expect(steps.filter((s) => s.kind === "turn")).toHaveLength(
      debate.turns.length,
    );
    expect(steps.filter((s) => s.kind === "check")).toHaveLength(
      debate.checks.length,
    );
  });

  it("a check it can't place still shows, at the end", () => {
    const odd = {
      ...debate,
      checks: [
        ...debate.checks,
        { ...debate.checks[0]!, stage: "decision" as const },
      ],
    };
    expect(timeline(odd).at(-1)).toMatchObject({
      kind: "check",
      check: { stage: "decision" },
    });
  });

  it("reads each role's output and says what the turn did", () => {
    const [first, risk, revised, pm] = [...debate.turns].sort(
      (a, b) => a.order - b.order,
    );
    expect(turnHeadline(first!, 0)).toBe("Proposes 4.0% of the fund");
    expect(turnHeadline(risk!, 0)).toBe("Accepts up to 3.0%");
    expect(turnHeadline(revised!, 1)).toBe("Revises to 3.0% of the fund");
    expect(turnHeadline(pm!, 0)).toBe("Approves at 3.0%");
    expect(turnView(first!).cited.length).toBe(16);
    expect(citedText(16)).toBe("16 sourced figures cited");
    expect(turnView(risk!).concerns.length).toBeGreaterThan(3);
    expect(turnView(pm!).prose).toMatch(/^I approve/);
    expect(turnHeadline({ ...pm!, withheld: true, output: null }, 0)).toBe(
      "Withheld",
    );
    // A shape it doesn't know reads as empty, never as a guess.
    expect(
      turnView({ ...pm!, output: { size: "big", exit_triggers: "none" } }),
    ).toMatchObject({ size: null, triggers: [], prose: null });
  });

  it("says exit triggers in words, from a turn or from a stored decision", () => {
    expect(turnView(debate.turns.at(-1)!).triggers.map(triggerText)).toEqual([
      "Sell if it falls 15.0% from cost",
      "Review if it trails SPY by 10.0%",
      "Take profit at 30.0% above cost",
    ]);
    expect(triggerText(parseTrigger("lag_spy:-0.1"))).toBe(
      "Review if it trails SPY by 10.0%",
    );
    expect(triggerText(parseTrigger("odd_rule"))).toBe(
      "odd rule: its threshold",
    );
  });

  it("the decision's size: the portfolio manager's, within the checked size", () => {
    expect(terms(debate)).toEqual({ pmSize: 0.03, checked: 0.03 });
    // A tighter mandate cuts the checked size, and the portfolio manager's with it.
    const tight = {
      ...debate,
      checks: debate.checks.map((c) => ({ ...c, max_size: 0.02 })),
    };
    expect(terms(tight)).toEqual({ pmSize: 0.02, checked: 0.02 });
    expect(terms({ ...debate, turns: [] })).toEqual({
      pmSize: null,
      checked: null,
    });
  });
});
