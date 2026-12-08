import { describe, expect, it } from "vitest";
import { callsEnabled } from "./features";

describe("callsEnabled", () => {
  it("is off unless the flag is exactly 1", () => {
    expect(callsEnabled({})).toBe(false);
    expect(callsEnabled({ NEXT_PUBLIC_GLINT_CALLS: "0" })).toBe(false);
    expect(callsEnabled({ NEXT_PUBLIC_GLINT_CALLS: "true" })).toBe(false);
    expect(callsEnabled({ NEXT_PUBLIC_GLINT_CALLS: "" })).toBe(false);
    expect(callsEnabled({ NEXT_PUBLIC_GLINT_CALLS: "1" })).toBe(true);
  });

  it("is off in mock mode unless the flag is set", () => {
    expect(callsEnabled({ NEXT_PUBLIC_GLINT_MOCK: "1" })).toBe(false);
    expect(
      callsEnabled({
        NEXT_PUBLIC_GLINT_MOCK: "1",
        NEXT_PUBLIC_GLINT_CALLS: "1",
      }),
    ).toBe(true);
  });
});
