import { describe, expect, it } from "vitest";
import nebulaJson from "../../../mocks/nebula.json";
import type { NebulaMockFile } from "@/mocks/nebula";
import { CHOICE_KEY, chooseFrom, readStoredChoice, writeChoice } from "./choice";

const options = (nebulaJson as unknown as NebulaMockFile).options;

function memory() {
  const m = new Map<string, string>();
  return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v), m };
}

describe("the pickers' memory", () => {
  it("starts on the config's defaults", () => {
    expect(chooseFrom(options, null)).toEqual({ model: "claude-sonnet-5-5", effort: "medium" });
  });
  it("keeps the last choice per browser", () => {
    const s = memory();
    writeChoice({ model: "claude-opus-5-5", effort: "xhigh" }, s);
    expect(JSON.parse(s.m.get(CHOICE_KEY)!)).toEqual({ model: "claude-opus-5-5", effort: "xhigh" });
    expect(chooseFrom(options, readStoredChoice(s))).toEqual({ model: "claude-opus-5-5", effort: "xhigh" });
  });
  it("drops a choice the options no longer offer, each half on its own", () => {
    expect(chooseFrom(options, { model: "claude-retired", effort: "high" })).toEqual({ model: "claude-sonnet-5-5", effort: "high" });
    expect(chooseFrom(options, { model: "claude-haiku-5-5", effort: "turbo" })).toEqual({ model: "claude-haiku-5-5", effort: "medium" });
  });
  it("reads a broken or missing store as nothing", () => {
    expect(readStoredChoice({ getItem: () => "{not json" })).toBeNull();
    expect(readStoredChoice(null)).toBeNull();
    expect(chooseFrom(options, "a string")).toEqual({ model: "claude-sonnet-5-5", effort: "medium" });
  });
});
