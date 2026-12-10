// Home's four exhibits show real work, frozen (docs/decisions/WT-59.md): web/mocks/home.json is
// written by web/scripts/home-sample.py from a running API on a real build, every figure copied
// from the API's answer with its build, ids and accession, and model-written words copied
// verbatim. Nothing here is typed in by hand. The page labels each exhibit "Illustrative sample".

import raw from "../../../mocks/home.json";

export interface FunnelStep {
  label: string;
  remaining: number;
  removed: number;
  removed_missing: number;
}

export interface Claim {
  key: string;
  value: number;
  unit: "frac" | "usd" | string;
  basis: string;
  period_end: string;
  accession: string;
  filed: string;
  build_id: string;
  url: string;
}

export interface Turn {
  agent: "analyst" | "risk" | "pm";
  model: string;
  size: number | null;
  text: string;
}

export interface HomeSample {
  made_at: string;
  build_id: string;
  company: { ticker: string; name: string; cik: string };
  screen: {
    preset_id: string;
    name: string;
    build_id: string;
    as_of: { fundamentals: string; prices: string };
    funnel: FunnelStep[];
    total: number;
    rows: { ticker: string; name: string; roic: number; gross_margin: number }[];
    rank: number;
  };
  report: { id: string; build_id: string; mode: string; claims: Record<string, Claim> };
  pitch: {
    id: string;
    report_id: string;
    direction: "long" | "short";
    prompt_version: string;
    created_at: string;
    slide: { index: number; of: number; title: string; text: string };
    revenue: { period_end: string; value: number; accession: string }[];
    max_size: number;
  };
  debate: {
    id: string;
    action: string;
    created_at: string;
    turns: Turn[];
    grounded: boolean;
    checks: { stage: string; limits: number; passed: number };
    decision: { outcome: string; size: number; mode: string };
  };
}

export const SAMPLE = raw as unknown as HomeSample;

/** The build's id as a date: "20261209T154435Z" → "2026-12-09". */
export const buildDate = (id: string): string => (/^(\d{4})(\d{2})(\d{2})/.exec(id) ?? []).slice(1).join("-");

/** The funnel's filter that removes the most companies, and how many of those had no value to test. */
export function biggestCut(funnel: readonly FunnelStep[]): FunnelStep | null {
  return funnel.slice(1).reduce<FunnelStep | null>((best, s) => (!best || s.removed > best.removed ? s : best), null);
}
