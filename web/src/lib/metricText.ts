import { plainText } from "./labels";

/**
 * A registry definition split for display: its first sentence is the formula (set in mono), the
 * rest is how inputs and nulls are handled (set in the sans). "fcf_ttm / market_cap. Keeps
 * negatives." → { formula: "fcf_ttm / market_cap", rules: "Keeps negatives." }
 */
export function splitDefinition(definition: string): { formula: string; rules: string } {
  const text = plainText(definition).trim();
  // A sentence ends at ". " before a capital or an opening bracket; decimals ("0.5") don't match.
  const m = /\.\s+(?=[A-Z(])/.exec(text);
  if (!m) return { formula: text.replace(/\.$/, ""), rules: "" };
  return { formula: text.slice(0, m.index), rules: text.slice(m.index + 1).trim() };
}

/** The dictionary entry for a metric. */
export const metricHref = (id: string) => `/metrics#${encodeURIComponent(id)}`;
