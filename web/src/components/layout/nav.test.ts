import { describe, expect, it } from "vitest";
import { navMain } from "./nav";

describe("navMain", () => {
  it("leaves Calls out while the flag is off", () => {
    expect(navMain(false).map((e) => e.label)).toEqual(["Screener", "Research", "Pitches", "Fund", "Library", "Lab"]);
  });
  it("lists Calls in its place while the flag is on", () => {
    expect(navMain(true).map((e) => e.label)).toEqual(["Screener", "Research", "Pitches", "Calls", "Fund", "Library", "Lab"]);
  });
});
