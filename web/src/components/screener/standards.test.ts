import { describe, expect, it } from "vitest";
import type { Store } from "@/lib/data/snapshot";
import { standardMix, standardOf } from "./standards";

// A store with just the parts standardOf reads: the cik index and the snapshot's column.
const store = {
  index: new Map([
    ["0000000001", 0],
    ["0000000002", 1],
    ["0000000003", 2],
  ]),
  rows: { accounting_standard: ["us-gaap", "ifrs-full", null] },
} as unknown as Store;

describe("accounting standards in results", () => {
  it("reads a server row's own field, even when the snapshot disagrees", () => {
    expect(standardOf({ cik: "0000000001", accounting_standard: "ifrs-full" }, store)).toBe("ifrs-full");
    expect(standardOf({ cik: "0000000002", accounting_standard: null }, store)).toBeNull();
  });

  it("falls back to the snapshot for live-preview rows, which carry no field", () => {
    expect(standardOf({ cik: "0000000002" }, store)).toBe("ifrs-full");
    expect(standardOf({ cik: "0000000003" }, store)).toBeNull();
    expect(standardOf({ cik: "0000000009" }, store)).toBeNull();
    expect(standardOf({ cik: "0000000001" }, null)).toBeNull();
  });

  it("is mixed only when both standards are present", () => {
    expect(standardMix([{ cik: "0000000001" }, { cik: "0000000003" }], store)).toEqual({ counts: { "us-gaap": 1, "ifrs-full": 0, dei: 0, none: 1 }, mixed: false });
    expect(standardMix([{ cik: "0000000001" }, { cik: "0000000002" }, { cik: "0000000002", accounting_standard: "us-gaap" }], store)).toEqual({
      counts: { "us-gaap": 2, "ifrs-full": 1, dei: 0, none: 0 },
      mixed: true,
    });
    expect(standardMix([], store).mixed).toBe(false);
  });
});
