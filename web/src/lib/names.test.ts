import { describe, expect, it } from "vitest";
import { displayName, shownName } from "./names";

describe("displayName", () => {
  it.each([
    ["ADOBE INC.", "Adobe"],
    ["UPWORK, INC", "Upwork"],
    ["Nutex Health Inc.", "Nutex Health"],
    ["MERCADOLIBRE INC", "Mercadolibre"],
    ["AMC NETWORKS INC", "AMC Networks"],
    ["BANK OF AMERICA CORP /DE/", "Bank of America"],
    ["Alight, Inc. / Delaware", "Alight"],
    ["Booking Holdings Inc.", "Booking"],
    ["COCA-COLA CO", "Coca-Cola"],
    ["eBay Inc.", "eBay"],
    ["Synthetic Co 0001", "Synthetic Co 0001"],
  ])("%s → %s", (raw, want) => {
    expect(displayName(raw)).toBe(want);
  });
});

describe("shownName", () => {
  it("shows the build's display name when it has one", () => {
    expect(shownName({ name: "ADOBE INC.", display_name: "Adobe" })).toBe("Adobe");
  });
  it("falls back to the cleaned SEC name when the display name is null or absent", () => {
    expect(shownName({ name: "ADOBE INC.", display_name: null })).toBe("Adobe");
    expect(shownName({ name: "UPWORK, INC" })).toBe("Upwork");
  });
});
