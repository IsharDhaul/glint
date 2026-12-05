import { describe, expect, it } from "vitest";
import { isLegacyScreenerLink, legacyRedirect, toQueryString } from "./legacyUrl";

describe("v0.1 links on / (D20)", () => {
  it("keeps every parameter, in order, repeated ones included", () => {
    expect(toQueryString({ s: "abc", t: "ADBE", d: "1", c: "ADBE,MSFT", mock: "ok" })).toBe("?s=abc&t=ADBE&d=1&c=ADBE%2CMSFT&mock=ok");
    expect(toQueryString({ x: ["1", "2"], gone: undefined })).toBe("?x=1&x=2");
    expect(toQueryString({})).toBe("");
  });

  it("sends each screener parameter to /screener", () => {
    for (const k of ["s", "t", "d", "c", "preset"]) {
      expect(isLegacyScreenerLink({ [k]: "v" })).toBe(true);
      expect(legacyRedirect({ [k]: "v" }, false)).toBe(`/screener?${k}=v`);
    }
  });

  it("an lz-string screen survives exactly (its alphabet includes + and -)", () => {
    const s = "N4IgJgzgNg+gbgUwE4QJYHsB-2IBcBGA";
    expect(new URLSearchParams(legacyRedirect({ s })!.split("?")[1]).get("s")).toBe(s);
  });

  it("a bare / goes to the screener now; once / is the dashboard it stays", () => {
    expect(legacyRedirect({})).toBe("/screener");
    expect(legacyRedirect({ mock: "ok" })).toBe("/screener?mock=ok");
    expect(legacyRedirect({}, false)).toBeNull();
    expect(legacyRedirect({ mock: "ok" }, false)).toBeNull();
  });
});
