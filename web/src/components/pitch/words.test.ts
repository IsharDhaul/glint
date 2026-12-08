import { describe, expect, it } from "vitest";
import mock from "../../../mocks/pitch.json";
import type { Pitch } from "@/lib/pitch";
import { WRITTEN, wordless, wordsNote } from "./words";

const plain = (mock.pitches["mock-pitch-long"] as unknown as { pitch: Pitch }).pitch;

/** The mock pitch with words on every written section but `without`, as `glint pitch` stores it. */
function written(without: string[] = []): Pitch {
  return {
    ...plain,
    prompt_version: "1+rules.2",
    sections: plain.sections.map((s) => (WRITTEN.includes(s.key) && !without.includes(s.key) ? { ...s, text: `Words for ${s.title}.` } : s)),
  };
}

describe("a pitch's words", () => {
  it("a plain pitch asked for no words, so none are missing and there is no note", () => {
    expect(plain.prompt_version).toBeNull();
    expect(wordless(plain)).toEqual([]);
    expect(wordsNote(plain)).toBeNull();
  });

  it("a written pitch says whose words they are", () => {
    expect(wordless(written())).toEqual([]);
    expect(wordsNote(written())).toBe(
      "The words on each slide are a model's argument for the long side, checked before they were kept: every figure in them is one of the report's. They are not facts.",
    );
  });

  it("a section whose words weren't kept is named, and valuation and sizing are never missing words", () => {
    const p = written(["thesis", "risks"]);
    expect(wordless(p).map((s) => s.key)).toEqual(["thesis", "risks"]);
    expect(wordsNote(p)).toContain("No words on Thesis, Risks: the model's failed Glint's checks or couldn't be written, so those slides show figures only.");
    expect(wordsNote(written(["catalysts"]))).toContain("so that slide shows figures only.");
    expect(p.sections.filter((s) => !WRITTEN.includes(s.key)).map((s) => s.key)).toEqual(["valuation", "sizing"]);
  });
});
