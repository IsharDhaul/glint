import type { Pitch } from "@/lib/pitch";

type Section = Pitch["sections"][number];

/** The sections a model writes words for (engine/glint/pitch/writer.py `WRITTEN`). Valuation and
 * sizing stay figures only: sizing is the limit checker's, never a model's. */
export const WRITTEN: readonly string[] = ["thesis", "variant_view", "catalysts", "risks", "change_our_mind"];

/** Sections the model was asked to write whose words weren't kept: they failed Glint's checks or
 * couldn't be written (principle 10: the plain view, and the page says so). Empty for a plain
 * pitch, where no section was asked for. */
export function wordless(pitch: Pitch): Section[] {
  if (!pitch.prompt_version) return [];
  return pitch.sections.filter((s) => WRITTEN.includes(s.key) && !s.text);
}

/** The sentence the canvas shows above a written pitch, naming any section without words. */
export function wordsNote(pitch: Pitch): string | null {
  if (!pitch.prompt_version) return null;
  const side = pitch.direction === "short" ? "short" : "long";
  const base = `The words on each slide are a model's argument for the ${side} side, checked before they were kept: every figure in them is one of the report's. They are not facts.`;
  const empty = wordless(pitch);
  if (empty.length === 0) return base;
  return `${base} No words on ${empty.map((s) => s.title).join(", ")}: the model's failed Glint's checks or couldn't be written, so ${empty.length === 1 ? "that slide shows" : "those slides show"} figures only.`;
}
