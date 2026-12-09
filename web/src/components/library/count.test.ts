import { describe, expect, it } from "vitest";
import { countWord, countWordCapital } from "./count";

describe("a count as a word", () => {
  it("spells whole numbers up to twenty", () => {
    expect(countWord(0)).toBe("no");
    expect(countWord(1)).toBe("one");
    expect(countWord(12)).toBe("twelve");
    expect(countWord(20)).toBe("twenty");
  });

  it("shows anything larger in figures, grouped", () => {
    expect(countWord(21)).toBe("21");
    expect(countWord(71)).toBe("71");
    expect(countWord(3921)).toBe("3,921");
  });

  it("capitalises the word at the start of a sentence and leaves figures alone", () => {
    expect(countWordCapital(12)).toBe("Twelve");
    expect(countWordCapital(71)).toBe("71");
  });
});
