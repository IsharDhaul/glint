import { describe, expect, it } from "vitest";
import { builtName, titleName } from "./title";

const HITS = [
  { ticker: "ADBE", name: "Adobe" },
  { ticker: "ADBL", name: "Adobe Lookalike" },
  { ticker: "BRK.B", name: "Berkshire Hathaway" },
];

describe("the build's name for a ticker", () => {
  it("is the hit with that ticker, not the first hit", () => {
    expect(builtName(HITS, "ADBE")).toBe("Adobe");
    expect(builtName([...HITS].reverse(), "ADBE")).toBe("Adobe");
  });

  it("ignores case and punctuation in the ticker", () => {
    expect(builtName(HITS, "adbe")).toBe("Adobe");
    expect(builtName(HITS, "BRK-B")).toBe("Berkshire Hathaway");
    expect(builtName(HITS, "brkb")).toBe("Berkshire Hathaway");
  });

  it("is null when the build has no such company, or nothing has answered yet", () => {
    expect(builtName(HITS, "AAPL")).toBeNull();
    expect(builtName(HITS, "ADB")).toBeNull(); // a prefix of two tickers is neither of them
    expect(builtName([], "ADBE")).toBeNull();
    expect(builtName(undefined, "ADBE")).toBeNull();
  });
});

describe("the name in the annual report's title", () => {
  it("is the build's name when the build has the company, whatever the filing calls it", () => {
    expect(titleName({ built: "Adobe", asking: false, filed: "ADOBE INC.", ticker: "ADBE" })).toBe("Adobe");
    expect(titleName({ built: "Synthetic Co 0001", asking: false, filed: null, ticker: "SYN0001" })).toBe("Synthetic Co 0001");
  });

  it("is the filing's own name when the build does not have the company", () => {
    expect(titleName({ built: null, asking: false, filed: "Apple Inc.", ticker: "AAPL" })).toBe("Apple Inc.");
  });

  it("is the ticker while the build is being asked, so the filing's name never shows first", () => {
    expect(titleName({ built: null, asking: true, filed: "ADOBE INC.", ticker: "ADBE" })).toBe("ADBE");
  });

  it("is the ticker when there is neither", () => {
    expect(titleName({ built: null, asking: false, filed: null, ticker: "ZZZZ" })).toBe("ZZZZ");
  });
});
