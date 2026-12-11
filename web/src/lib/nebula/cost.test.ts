import { describe, expect, it } from "vitest";
import nebulaJson from "../../../mocks/nebula.json";
import type { components } from "@/lib/api/types";
import type { NebulaMockFile } from "@/mocks/nebula";
import { costLine, replyCosts } from "./cost";

const file = nebulaJson as unknown as NebulaMockFile;
const usage: components["schemas"]["UsageResponse"] = { build_id: null, month: "2026-12-01", spent_usd: 3, monthly_budget_usd: 100, run_budget_usd: 1, warn_fraction: 0.8, calls: 10, cache_hits: 0, by_purpose: [], model_available: true };
const at = (model: string, cost: number, when = "2026-12-10T14:00:00Z", id = `${model}-${cost}`) => ({ id, model, cost, at: when });

describe("costLine", () => {
  const base = { usage, modelAvailable: true, model: "claude-sonnet-5-5", modelName: "Sonnet 5.5" };
  it("averages this month's replies on the model picked, each reply once", () => {
    const line = costLine({ ...base, history: [at("claude-sonnet-5-5", 0.03), at("claude-sonnet-5-5", 0.05), at("claude-sonnet-5-5", 0.05), at("claude-opus-5-5", 0.4), at("claude-sonnet-5-5", 0.9, "2026-11-30T23:00:00Z")] });
    expect(line).toMatchObject({ kind: "estimate", replies: 2 });
    expect(line.kind === "estimate" && line.estimate).toBeCloseTo(0.04);
    expect(line.text).toBe("About $0.04 a reply with Sonnet 5.5: the average of its 2 replies in your recent chats this month.");
  });
  it("follows the model: with no reply on it this month, it says the cap one reply stops at", () => {
    const line = costLine({ ...base, model: "claude-opus-5-5", modelName: "Opus 5.5", history: [at("claude-sonnet-5-5", 0.04)] });
    expect(line).toEqual({ kind: "cap", cap: 1, text: "No reply with Opus 5.5 in your recent chats this month to average. A reply stops at $1.00, the cap on one reply." });
  });
  it("says Nebula can't answer with no key, or with the budget spent", () => {
    expect(costLine({ ...base, modelAvailable: false, history: [] }).kind).toBe("no_key");
    expect(costLine({ ...base, usage: { ...usage, model_available: false }, history: [] }).kind).toBe("no_key");
    const spent = costLine({ ...base, usage: { ...usage, spent_usd: 100 }, history: [at("claude-sonnet-5-5", 0.04)] });
    expect(spent.kind).toBe("budget");
    expect(spent.text).toContain("$100");
  });
});

describe("replyCosts", () => {
  it("leaves out a reply that ran no model: it cost nothing and says nothing of the next one", () => {
    const items = file.conversations[0]!.items;
    const end = items.at(-1)!;
    const free = { ...end, id: "free", kind: "plain" as const, answer: null, plain: { reason: "no_api_key" as const, message: "No key.", grounding: null }, cost_usd: 0 };
    expect(replyCosts([...items, free]).map((c) => c.id)).toEqual([end.id]);
  });

  it("reads each finished reply's own totals and nothing else", () => {
    const items = file.conversations.flatMap((c) => c.items);
    const costs = replyCosts(items);
    expect(costs.map((c) => [c.model, c.cost])).toEqual([
      ["claude-sonnet-5-5", 0.0443948],
      ["claude-sonnet-5-5", 0.0182726],
      ["claude-sonnet-5-5", 0.004547],
    ]);
  });
});
