import type { components } from "@/lib/api/types";

type Preset = components["schemas"]["Preset"];
type Universe = components["schemas"]["Universe"];

// Mock-only stand-ins until WT-04/WT-10 commit config/presets/*.json. Shapes follow the Preset
// contract; logic follows SPEC §2.8. The real presets replace these via /api/presets in WT-09.

const BASE_UNIVERSE: Universe = {
  exchanges: ["NYSE", "Nasdaq"],
  exclude_kinds: ["spac", "fund", "shell"],
  include_foreign_filers: false,
  include_stale: false,
  include_no_facts: false,
  market_cap_min: 300_000_000,
  avg_dollar_volume_min: 1_000_000,
};

export const MOCK_PRESETS: Preset[] = [
  {
    id: "quality-compounders",
    name: "Quality compounders",
    summary: "High returns on capital, strong margins and steady growth, without much debt.",
    how_to_read: "Looks for businesses that turn capital into cash efficiently. It misses young companies whose returns haven't shown up yet.",
    source: "Common quality-investing heuristics",
    screen: {
      dsl_version: 1,
      name: "Quality compounders",
      universe: BASE_UNIVERSE,
      filters: {
        op: "and",
        children: [
          { metric: "roic", cmp: "gte", value: 0.15, missing: "fail" },
          { metric: "gross_margin", cmp: "gte", value: 0.4, missing: "fail" },
          { metric: "revenue_cagr_3y", cmp: "gte", value: 0.08, missing: "fail" },
          { metric: "net_debt_to_ebitda", cmp: "lte", value: 2, missing: "pass" },
          { metric: "fcf_margin", cmp: "gte", value: 0.1, missing: "fail" },
        ],
      },
      rank: {
        method: "percentile_composite",
        within: "universe",
        factors: [
          { metric: "roic", weight: 0.5 },
          { metric: "fcf_yield", weight: 0.5 },
        ],
        min_factor_coverage: 0.7,
      },
      columns: ["market_cap", "roic", "gross_margin", "revenue_cagr_3y", "net_debt_to_ebitda", "fcf_margin", "fcf_yield"],
      sort: null,
      limit: 100,
      near_misses: true,
    },
  },
  {
    id: "magic-formula",
    name: "Magic Formula",
    summary: "Cheap and good: rank by earnings yield and return on capital, show the top 30.",
    how_to_read: "Ranks every company on two measures and adds the ranks. It excludes financials and utilities, where EBIT/EV isn't comparable.",
    source: "Greenblatt, The Little Book That Beats the Market (2005)",
    screen: {
      dsl_version: 1,
      name: "Magic Formula",
      universe: {
        ...BASE_UNIVERSE,
        market_cap_min: 1_000_000_000,
        sectors_exclude: ["Banks", "Insurance", "Capital Markets", "Utilities"],
      },
      filters: { op: "and", children: [] },
      rank: {
        method: "rank_sum",
        within: "universe",
        factors: [
          { metric: "ebit_ev", weight: 1 },
          { metric: "greenblatt_roc", weight: 1 },
        ],
        min_factor_coverage: 1,
      },
      columns: ["market_cap", "ebit_ev", "greenblatt_roc"],
      sort: null,
      limit: 30,
      near_misses: false,
    },
  },
  {
    id: "dilution-watch",
    name: "Dilution watch (red flags)",
    summary: "Share count up 10%+ in a year, or stock comp above 15% of revenue.",
    how_to_read: "A risk screen, not a buy list. Each name is a question about who is paying for growth.",
    source: "Risk screen",
    screen: {
      dsl_version: 1,
      name: "Dilution watch",
      universe: BASE_UNIVERSE,
      filters: {
        op: "and",
        children: [
          {
            op: "or",
            children: [
              { metric: "share_count_change_yoy", cmp: "gte", value: 0.1, missing: "fail" },
              { metric: "sbc_to_revenue", cmp: "gte", value: 0.15, missing: "fail" },
            ],
          },
        ],
      },
      rank: null,
      columns: ["market_cap", "share_count_change_yoy", "sbc_to_revenue", "fcf_margin"],
      sort: { by: "share_count_change_yoy", dir: "desc" },
      limit: 100,
      near_misses: true,
    },
  },
];
