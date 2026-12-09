import { formatCount } from "@/lib/format";

// A count spelt as a word, for titles and leads that open with one ("Twelve starting screens").
// The count is always the API's, never a fixed word: past twenty it is shown in figures.

const WORDS = ["no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty"];

/** 12 → "twelve"; 71 → "71"; anything that is not a whole number from 0 to 20 → its figures. */
export function countWord(n: number): string {
  return (Number.isInteger(n) && n >= 0 ? WORDS[n] : undefined) ?? formatCount(n);
}

/** The same, opening a sentence: 12 → "Twelve". */
export function countWordCapital(n: number): string {
  const w = countWord(n);
  return w.charAt(0).toUpperCase() + w.slice(1);
}
