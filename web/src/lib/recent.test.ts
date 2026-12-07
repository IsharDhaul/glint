import { describe, expect, it } from "vitest";
import { type Recent, withOpened } from "./recent";

const item = (n: number, href = `/x/${n}`): Recent => ({ kind: "Metric", label: `M${n}`, href, at: `2026-01-0${(n % 9) + 1}T00:00:00Z` });

describe("recently opened", () => {
  it("puts the newest first and keeps one entry per place", () => {
    const list = withOpened([item(1), item(2)], item(3, "/x/2"));
    expect(list.map((x) => x.label)).toEqual(["M3", "M1"]);
  });

  it("keeps the last eight", () => {
    let list: Recent[] = [];
    for (let n = 0; n < 12; n++) list = withOpened(list, item(n));
    expect(list).toHaveLength(8);
    expect(list[0]!.label).toBe("M11");
  });
});
