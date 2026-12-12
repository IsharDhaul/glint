import { describe, expect, it } from "vitest";
import { crossfades, shellOf } from "@/components/sky/SkyPage";

describe("the same-shell rule (MOTION.md §8, WT-73)", () => {
  it("every path under /nebula is Nebula's one shell; any other path is its own", () => {
    expect(shellOf("/nebula")).toBe("/nebula");
    expect(shellOf("/nebula/000c702")).toBe("/nebula");
    expect(shellOf("/nebulae")).toBe("/nebulae");
    expect(shellOf("/research/ADBE")).toBe("/research/ADBE");
  });

  it("the page crossfades between two shells, never inside one", () => {
    expect(crossfades("/", "/nebula")).toBe(true);
    expect(crossfades("/nebula/000c702", "/screener")).toBe(true);
    expect(crossfades("/nebula", "/nebula/000c702")).toBe(false);
    expect(crossfades("/nebula/000c701", "/nebula/000c702")).toBe(false);
    expect(crossfades("/research/ADBE", "/research/ADBE")).toBe(false);
  });
});
