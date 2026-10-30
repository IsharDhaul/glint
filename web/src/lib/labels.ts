import type { components } from "./api/types";

type S = components["schemas"];

// Plain-English names for registry enums, shared by the picker, dictionary and company view.

export const CATEGORY_LABEL: Record<S["Category"] | "classification", string> = {
  size_liquidity: "Size & liquidity",
  valuation: "Valuation",
  profitability: "Profitability",
  growth: "Growth",
  balance_sheet: "Balance sheet",
  efficiency: "Efficiency",
  quality: "Quality",
  price_momentum: "Price & momentum",
  data_quality: "Data quality",
  classification: "Classification",
};

export const CATEGORY_ORDER = Object.keys(CATEGORY_LABEL) as (S["Category"] | "classification")[];

export const BASIS_LABEL: Record<S["Basis"], string> = {
  ttm: "TTM (trailing twelve months)",
  mrq: "MRQ (most recent quarter)",
  fy: "FY (fiscal year)",
  q: "Quarter",
  daily: "Daily",
  mixed: "Mixed (price and filings)",
  build: "Build",
};

export const UNIT_LABEL: Record<S["Unit"], string> = {
  usd: "US dollars",
  frac: "percent",
  pp: "percentage points",
  x: "multiple (x)",
  days: "days",
  score: "score",
  bool: "yes / no",
  text: "text",
};

export const BETTER_LABEL: Record<S["Better"], string> = { higher: "↑ higher is better", lower: "↓ lower is better", neutral: "· neutral" };

export const TIER_LABEL: Record<S["Tier"], string> = { sec: "SEC filings (tier 1)", price: "needs a market price (tier 2)" };

export const SCOPE_LABEL: Record<S["ApplicabilityScope"], string> = {
  banks: "Banks",
  insurance: "Insurance",
  capital_markets: "Capital markets",
  reits: "REITs",
  utilities: "Utilities",
  foreign_filers: "Foreign filers",
};
