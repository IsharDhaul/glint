# Glint: Stock Screener Plan

> **Version** 1.0 · 28 Oct 2026 · Owner: Ishar
> **Status:** Draft for your review. Nothing coded yet.
> **One line:** Glint sifts every US-listed company that files with the SEC. You can see why each one passed, how close the near misses came, and where every number came from.

**How to use this document**

- **Parts 1–7 are the product and engineering spec.** In WT-00 they get copied into the repo as `docs/SPEC.md`.
- **Part 8 is the worktree playbook.** It covers how you run parallel Claude Code sessions without merge chaos.
- **Part 9 has one self-contained brief per worktree.** In WT-00 each brief gets copied to `docs/worktrees/WT-NN-name.md`. Every brief ends with a prompt you paste into Claude Code.
- **The appendices are reference material:** a starter `CLAUDE.md`, the XBRL concept map, the SIC→sector map, test tickers and a glossary.

---

## Contents

- **Part 1:** What Glint is
- **Part 2:** Product spec
- **Part 3:** UX and design
- **Part 4:** Data
- **Part 5:** Architecture and tech stack
- **Part 6:** Roadmap and milestones
- **Part 7:** Risks, failure modes and pre-mortem
- **Part 8:** Worktree playbook
- **Part 9:** Worktree briefs (WT-00 → WT-15)
- **Appendices:**
  - A: Starter CLAUDE.md
  - B: XBRL concept map
  - C: SIC → sector map
  - D: Test tickers
  - E: Glossary
  - F: Sources

---

# Part 1: What Glint is

## 1.1 Pitch

Glint is a fundamentals-first stock screener for US-listed companies.

1. You define a universe.
2. You stack filters.
3. Glint shows how many companies survive each filter: the **sieve**.
4. It ranks the survivors: the **glints**.
5. It lists the companies that missed by one filter: the **near misses**.

Every number has a visible definition and links back to the SEC filing it came from.

## 1.2 Why build it

Existing free screeners (Finviz, Yahoo, TradingView, broker tools) are fast, but they share four problems:

| Problem | What it costs you | What Glint does instead |
|---|---|---|
| **Opaque numbers.** Ratios come from a data vendor with no formula shown. | You can't tell whether "P/E 14" is TTM, forward, GAAP or adjusted. You can't defend it in a pitch. | Glint computes every ratio itself from SEC filings. The formula, inputs, period and filing are one click away. |
| **No "why".** You get a list, not a reason. | You can't see which filter did the real cutting. | The sieve shows the count after each filter, so you can see the binding constraint. |
| **Hard cut-offs hide good ideas.** | A great company with ROIC of 14.9% vanishes from a "≥ 15%" screen. | The near-misses panel lists companies that failed exactly one filter, and by how much. |
| **Garbage for some sectors.** | EV/EBITDA and gross margin for a bank are meaningless, but they show up anyway. | An applicability matrix marks those cells **n/m** and gives the reason. |

**Why it matters for you:** idea generation for Nexus pitches, sector sweeps and thesis checks ("which semis have expanding margins and net cash?"). It also teaches you financial statement analysis, because every metric definition is visible.

## 1.3 Users and jobs to be done

| User | Job | What success looks like |
|---|---|---|
| You (primary) | "Give me 20 names worth an hour of research each." | A screen run takes under 2 minutes. The shortlist exports to CSV. |
| You, learning | "What does ROIC actually mean, and how is it built from the 10-K?" | The metric dictionary shows the formula, XBRL inputs and a worked example for a real company. |
| Nexus analysts (later) | "Show me the cheapest quality names in Industrials this week." | A shared preset plus a shareable link. |
| You, checking a thesis | "Is this company unusual compared with its sector?" | Sector-percentile filters plus the company drawer. |

## 1.4 What Glint is *not*

- **Not a buy/sell tool.** It raises flags as questions, never verdicts. The footer on every page reads: *"Educational tool. Not investment advice."*
- **Not real-time.** Data is end-of-day. Fundamentals arrive as filings get filed.
- **Not global.** The universe is US-listed SEC filers. Foreign companies filing 20-F/40-F are included, with the limits listed in §4.3.
- **Not a backtester (yet).** Doing it honestly needs point-in-time data and delisted companies (§2.15). Glint starts archiving snapshots on day one so that's possible later.
- **Not Taproot.** Taproot explains one company in depth. Glint finds candidates across thousands. They are separate repos and products. Glint copies Taproot's *conventions*, not its code.

## 1.5 Principles (non-negotiable)

These go into `CLAUDE.md` word for word. Every worktree must respect them.

1. **If a number matters, it comes from the source document.** SEC XBRL filings are tier 1. Market prices are a labelled tier 2. AI never supplies numbers.
2. **State your definition.** Every metric carries its formula, inputs (XBRL tags), period basis (TTM/FY/MRQ) and unit. The UI shows them.
3. **Never fabricate.** A missing value is `null` with a **reason code**: "—" in the UI means *missing*, "n/m" means *not meaningful*. No estimates, no fills, no silent zeros.
4. **Compute it yourself.** Glint never imports vendor-computed ratios.
5. **Questions, not verdicts.** Flags are phrased as questions with the evidence attached.
6. **Universe honesty.** Glint always shows what's excluded and why. It never implies the screen covers companies it doesn't.
7. **Comparability before cleverness.** If two companies' numbers aren't comparable (sector, currency, accounting standard), Glint says so instead of ranking them side by side.
8. **Thresholds live in config, never in code.** That covers `config/thresholds.yaml`, `config/metrics.yaml` and `config/presets/`.
9. **Never lose user data.** Pipeline rebuilds can't touch saved screens or watchlists, which live in a separate database file.

## 1.6 Glint and Taproot

- **Separate repos:** `~/Claude/Glint` and `~/Claude/Taproot`. No shared code and no shared database.
- **Shared conventions:** the `preferences.md` you made from Taproot is the baseline: docs at the root, the decisions log, a CLI per feature, fixture-based tests, the SEC gateway pattern and the data principles.
- **Optional link later (v2, P2):** an "Open in Taproot" button that deep-links a ticker, configured by `TAPROOT_URL` in `.env`. Glint must work perfectly without it.

## 1.7 Success criteria for the MVP (v0.1)

The MVP counts as done only when **all** of these are true:

- [ ] One command (`glint refresh`) rebuilds everything from the SEC bulk files and prices. If it fails, the previous build stays live.
- [ ] The universe is built, and real counts by exchange, sector and kind are recorded in `docs/decisions/`.
- [ ] Every P0 metric (§2.4) is live and shows its definition.
- [ ] Core-metric coverage is **≥ 90%** for non-financial US-GAAP filers that filed a 10-K in the last 15 months. This is a target to measure; the real figure gets recorded.
- [ ] `POST /api/screen` p95 is **under 300 ms** on the full universe with 10 filters.
- [ ] **30 golden values** have been hand-checked against filings and pass in tests.
- [ ] 12 presets are working, each with its definition and source.
- [ ] Every null in the snapshot has a reason code (enforced by a test).
- [ ] You've used it for one real Nexus idea-generation session and logged what was missing.

---

# Part 2: Product spec

## 2.1 The core loop

```
Universe ─▶ Filters ─▶ Sieve (counts per step) ─▶ Rank ─▶ Results ─▶ Inspect (drawer) ─▶ Export / Save
   ▲                                                              │
   └──────────────── tweak thresholds using near misses ◀──────────┘
```

## 2.2 Features by phase

Priority: **P0** = MVP must-have · **P1** = v1 · **P2** = v2 · **R** = research or later.

| # | Feature | Priority | Worktree |
|---|---|---|---|
| F1 | Universe builder: exchange, sector, kind exclusions, market-cap band, liquidity floor, filing freshness | P0 | 01, 04, 05 |
| F2 | Metric library, P0 set (~50 metrics, including everything the presets use) with definitions | P0 | 06 |
| F3 | Filter builder: comparators, AND/OR groups, missing-value handling | P0 | 04, 05 |
| F4 | Relative filters: percentile within universe or sector, vs sector median | P0 | 04 |
| F5 | Sieve (funnel counts per filter) | P0 | 04, 05 |
| F6 | Near misses (failed exactly one filter) | P0 | 04, 05 |
| F7 | Ranking: weighted percentile composite plus rank-sum (Greenblatt style), with factor contributions | P0 | 04 |
| F8 | Results table: virtualized, sortable, column picker, null-reason tooltips | P0 | 05 |
| F9 | Company drawer: key metrics, sparklines, flags, source filing links | P0 | 05, 08 |
| F10 | Distribution histogram under each filter's threshold input | P0 | 05, 08 |
| F11 | 12 presets with definitions and citations | P0 | 10 |
| F12 | Metric dictionary page (generated from the registry) | P0 | 05, 10 |
| F13 | CSV export and shareable URL state | P0 | 05, 08 |
| F14 | Data freshness ("as of") everywhere, plus a staleness flag | P0 | 06, 05 |
| F15 | One-command refresh with build-then-swap | P0 | 07 |
| F16 | Flags engine (questions, not verdicts) | P0 | 06 |
| F17 | Snapshot archive from day one (future point-in-time data) | P0 | 06, 07 |
| F18 | P1 metrics (the rest of §2.4) | P1 | 06 |
| F19 | Saved screens, watchlists, "new entrants and leavers since last run" | P1 | 12 |
| F20 | FX conversion plus ADR ratios so foreign filers get price-based metrics | P1 | 03, 06 |
| F21 | Restatement detection flag | P1 | 03, 06 |
| F22 | Metric history charts and snapshot browser | P1 | 14 |
| F23 | Natural-language screens (Claude → Screen JSON, user confirms) | P2 | 13 |
| F24 | Hosting for Nexus, with auth and a scheduled refresh | P2 | 15 |
| F25 | "Open in Taproot" link | P2 | 12 (small add-on) |
| F26 | Insider buying signals (Form 4) | R | later |
| F27 | Point-in-time backtesting | R | 14 (spike only) |

## 2.3 Universe

**Default universe:**

- Every CIK with at least one ticker on **NYSE, Nasdaq or NYSE American**, from the SEC's `company_tickers_exchange.json`.
- **Excluded by default** (each is a toggleable chip):
  - SPACs and blank checks (SIC 6770)
  - Funds and trusts (SIC 6722, 6726)
  - Shell companies
  - OTC listings
  - CIKs with no XBRL financial facts
- **Included but labelled:**
  - Financials (Banks, Insurance, Capital Markets), with sector-specific n/m rules (§4.5)
  - REITs
  - Foreign private issuers (20-F/40-F filers)
- **Freshness rule:** a company whose latest annual report is more than 15 months old (configurable) is still included but flagged **STALE**. A universe toggle can exclude stale filers.
- **Share classes:** one row per company (CIK), not per ticker. GOOG and GOOGL are one company. The primary ticker is the most liquid listed class (from price data), and market cap sums all classes (§4.3).

**Universe controls in the UI:**

- Exchanges
- Sectors to include or exclude
- Kinds to exclude
- Include foreign filers
- Market cap min and max
- Average daily dollar volume min (default $1M)
- Maximum days since last filing

## 2.4 Metric library

**Conventions**

- **Units:** `usd` · `frac` (a fraction; 0.15 displays as 15.0%) · `pp` (percentage points, stored as a fraction: 0.02 = +2.0 pp) · `x` (a multiple) · `days` · `score` · `bool`.
- **Basis:**
  - `TTM` is the trailing twelve months of flows.
  - `MRQ` is the most recent balance-sheet instant.
  - `FY` is fiscal-year series.
  - Averages are `(now + 1 year ago) / 2` of balance-sheet items.
- **Tier:** `sec` means fundamentals only. `price` means it needs a market price, and those cells get a price as-of timestamp.
- **Better:** `↑` higher is better, `↓` lower is better, `·` neutral. This sets the direction in percentile ranking.
- **Null rules:** see "Null reason codes" at the end of this section.

### Size and liquidity

| id | Name | Definition | Unit | Better | Tier | P |
|---|---|---|---|---|---|---|
| `price` | Price | Last close | usd | · | price | P0 |
| `market_cap` | Market cap | Price × shares outstanding, all classes (§4.3) | usd | · | price | P0 |
| `enterprise_value` | Enterprise value | market_cap + total_debt + preferred + minority_interest − cash − st_investments | usd | · | price | P0 |
| `revenue_ttm` | Revenue (TTM) | Sum of the last 4 discrete quarters | usd | · | sec | P0 |
| `avg_dollar_volume_3m` | Avg $ volume (3m) | mean(close × volume) over the last 63 sessions | usd | ↑ | price | P0 |

### Valuation (all price tier)

| id | Name | Definition | Unit | Better | P |
|---|---|---|---|---|---|
| `pe_ttm` | P/E (TTM) | market_cap / net_income_ttm. Null if NI ≤ 0 | x | ↓ | P0 |
| `earnings_yield` | Earnings yield | net_income_ttm / market_cap (keeps negatives) | frac | ↑ | P0 |
| `ev_ebit` | EV/EBIT | EV / ebit_ttm. Null if EBIT ≤ 0 | x | ↓ | P0 |
| `ebit_ev` | EBIT/EV | ebit_ttm / EV. Null if EV ≤ 0 | frac | ↑ | P0 |
| `ev_ebitda` | EV/EBITDA | EV / ebitda_ttm. Null if ≤ 0 | x | ↓ | P0 |
| `ev_sales` | EV/Sales | EV / revenue_ttm | x | ↓ | P0 |
| `p_fcf` | P/FCF | market_cap / fcf_ttm. Null if FCF ≤ 0 | x | ↓ | P1 |
| `fcf_yield` | FCF yield | fcf_ttm / market_cap (keeps negatives) | frac | ↑ | P0 |
| `pb` | P/B | market_cap / equity. Null if equity ≤ 0 | x | ↓ | P0 |
| `dividend_yield` | Dividend yield | dividends_paid_ttm / market_cap | frac | ↑ | P0 |
| `buyback_yield` | Net buyback yield | (buybacks_ttm − stock_issued_ttm) / market_cap | frac | ↑ | P0 |
| `shareholder_yield` | Shareholder yield | dividend_yield + buyback_yield | frac | ↑ | P0 |
| `ncav_to_mcap` | NCAV / market cap | (current_assets − total_liabilities) / market_cap | frac | ↑ | P0 |

> **Design note: use yields, not multiples, to rank.** A P/E ratio breaks at zero and flips meaning below it. Yields (`earnings_yield`, `fcf_yield`, `ebit_ev`) run smoothly through zero, so losses rank last instead of disappearing. Presets rank on yields and display multiples.

### Profitability and returns (sec tier)

| id | Name | Definition | Unit | Better | P |
|---|---|---|---|---|---|
| `gross_margin` | Gross margin | gross_profit_ttm / revenue_ttm | frac | ↑ | P0 |
| `operating_margin` | Operating margin | ebit_ttm / revenue_ttm (EBIT = reported operating income) | frac | ↑ | P0 |
| `ebitda_margin` | EBITDA margin | ebitda_ttm / revenue_ttm (EBITDA = operating income + D&A) | frac | ↑ | P1 |
| `net_margin` | Net margin | net_income_ttm / revenue_ttm | frac | ↑ | P0 |
| `fcf_margin` | FCF margin | fcf_ttm / revenue_ttm (FCF = CFO − capex) | frac | ↑ | P0 |
| `roe` | ROE | net_income_ttm / avg equity. Null if avg equity ≤ 0 | frac | ↑ | P0 |
| `roa` | ROA | net_income_ttm / avg total_assets | frac | ↑ | P0 |
| `roic` | ROIC | nopat_ttm / avg invested_capital. NOPAT = EBIT × (1 − t). t = effective tax rate clamped to [0, 35%]; if pre-tax income ≤ 0, t = 21% with note `ASSUMED_TAX_RATE`. Invested capital = total_debt + equity + minority_interest − cash − st_investments; null if ≤ 0 | frac | ↑ | P0 |
| `greenblatt_roc` | Return on capital (Greenblatt) | ebit_ttm / (net_working_capital + net_ppe). NWC = (current_assets − cash − st_investments) − (current_liabilities − debt_current). Null if denominator ≤ 0 | frac | ↑ | P0 |
| `cash_conversion` | Cash conversion | cfo_ttm / net_income_ttm. Null if NI ≤ 0 | x | ↑ | P0 |
| `sbc_to_revenue` | SBC / revenue | sbc_ttm / revenue_ttm | frac | ↓ | P0 |
| `fcf_after_sbc_margin` | FCF after SBC margin | (fcf_ttm − sbc_ttm) / revenue_ttm | frac | ↑ | P1 |

### Growth (sec tier)

| id | Name | Definition | Unit | Better | P |
|---|---|---|---|---|---|
| `revenue_growth_yoy` | Revenue growth (YoY) | revenue_ttm / revenue_ttm_1y_ago − 1 | frac | ↑ | P0 |
| `revenue_cagr_3y` | Revenue CAGR (3y) | (rev_FY0 / rev_FY−3)^(1/3) − 1. Null if start ≤ 0 | frac | ↑ | P0 |
| `revenue_cagr_5y` | Revenue CAGR (5y) | Same, over 5 fiscal years | frac | ↑ | P1 |
| `eps_growth_yoy` | EPS growth (YoY) | Diluted EPS TTM vs 1 year ago. Null if prior ≤ 0 | frac | ↑ | P0 |
| `ebit_growth_yoy` | EBIT growth (YoY) | Null if prior ≤ 0 | frac | ↑ | P1 |
| `fcf_growth_yoy` | FCF growth (YoY) | Null if prior ≤ 0 | frac | ↑ | P1 |
| `gross_margin_change_yoy` | Gross margin change | gross_margin − gross_margin_1y_ago | pp | ↑ | P0 |
| `operating_margin_change_yoy` | Operating margin change | Same, for operating margin | pp | ↑ | P0 |
| `share_count_change_yoy` | Share count change | diluted_shares_latest_q / same quarter 1y ago − 1 | frac | ↓ | P0 |
| `rule_of_40` | Rule of 40 | revenue_growth_yoy + fcf_margin | frac | ↑ | P0 |

### Balance sheet and health

| id | Name | Definition | Unit | Better | Tier | P |
|---|---|---|---|---|---|---|
| `net_debt` | Net debt | total_debt − cash − st_investments (negative = net cash) | usd | ↓ | sec | P0 |
| `net_debt_to_ebitda` | Net debt / EBITDA | Null if EBITDA ≤ 0 | x | ↓ | sec | P0 |
| `debt_to_equity` | Debt / equity | total_debt / equity. Null if equity ≤ 0 | x | ↓ | sec | P0 |
| `current_ratio` | Current ratio | current_assets / current_liabilities | x | ↑ | sec | P0 |
| `quick_ratio` | Quick ratio | (cash + st_investments + receivables) / current_liabilities | x | ↑ | sec | P1 |
| `interest_coverage` | Interest coverage | ebit_ttm / interest_expense_ttm. Null if no interest expense is reported (note `NO_INTEREST_EXPENSE`) | x | ↑ | sec | P0 |
| `altman_z` | Altman Z (1968) | 1.2·WC/TA + 1.4·RE/TA + 3.3·EBIT/TA + 0.6·MktCap/TL + 1.0·Sales/TA. n/m for financials | score | ↑ | price | P1 |
| `cash_to_mcap` | Cash / market cap | (cash + st_investments) / market_cap | frac | ↑ | price | P0 |
| `goodwill_to_assets` | Goodwill + intangibles / assets | (goodwill + intangibles) / total_assets | frac | ↓ | sec | P1 |

### Efficiency and reinvestment (sec tier)

| id | Name | Definition | Unit | Better | P |
|---|---|---|---|---|---|
| `asset_turnover` | Asset turnover | revenue_ttm / avg total_assets | x | ↑ | P1 |
| `dso` | Days sales outstanding | receivables / revenue_ttm × 365 | days | ↓ | P1 |
| `dio` | Days inventory | inventory / cost_of_revenue_ttm × 365 | days | ↓ | P1 |
| `dpo` | Days payables | accounts_payable / cost_of_revenue_ttm × 365 | days | · | P1 |
| `cash_conversion_cycle` | Cash conversion cycle | dso + dio − dpo | days | ↓ | P1 |
| `capex_to_revenue` | Capex / revenue | capex_ttm / revenue_ttm | frac | · | P1 |
| `capex_to_dna` | Capex / D&A | capex_ttm / dna_ttm | x | · | P1 |

### Quality and accounting

| id | Name | Definition | Unit | Better | Tier | P |
|---|---|---|---|---|---|---|
| `piotroski_f` | Piotroski F-score | The 9 binary tests from Piotroski (2000), using the latest FY vs the prior FY. All 9 parts are stored for drill-down. n/m for banks and insurers | score | ↑ | sec | P0 |
| `accruals_ratio` | Accruals ratio (Sloan-style) | (net_income_ttm − cfo_ttm) / avg total_assets | frac | ↓ | sec | P0 |
| `payout_ratio` | Payout ratio | dividends_paid_ttm / net_income_ttm. Null if NI ≤ 0 | frac | · | sec | P1 |
| `fcf_payout_ratio` | FCF payout | dividends_paid_ttm / fcf_ttm. Null if FCF ≤ 0 | frac | ↓ | sec | P0 |
| `dps_no_cut_5y` | No dividend cut (5y) | True if dividends per share declared never fell by more than 1% year on year across the last 5 FYs. Null if fewer than 5 FYs or the tag is absent | bool | ↑ | sec | P0 |

### Price and momentum (price tier, price return only, excludes dividends)

| id | Name | Definition | Unit | Better | P |
|---|---|---|---|---|---|
| `return_1m` / `_3m` / `_6m` / `_12m` | Price return | Split-adjusted close vs close N sessions ago (21/63/126/252) | frac | · | P0 |
| `momentum_12_1` | 12–1 momentum | Return from t−252 to t−21 | frac | ↑ | P1 |
| `pct_from_52w_high` | Off 52-week high | close / max(close, 252 sessions) − 1 | frac | · | P0 |
| `volatility_1y` | Volatility (1y) | stdev(daily log returns, 252) × √252 | frac | ↓ | P1 |

### Data quality (always on)

| id | Name | Definition | Unit | P |
|---|---|---|---|---|
| `data_coverage` | Coverage | Share of the 20 core line items present for the latest TTM/MRQ | frac | P0 |
| `days_since_filing` | Days since last filing | Today − latest 10-K/10-Q/20-F/40-F filing date | days | P0 |
| `flag_count` | Flags | Number of active flags | score | P0 |

### Null reason codes (one per null cell, stored in `metric_notes`)

| Code | Shown as | Meaning |
|---|---|---|
| `MISSING_INPUT` | — | A required input isn't in the filings. The note names the input. |
| `NEGATIVE_DENOMINATOR` | n/m | For example P/E with a loss, or P/B with negative equity. |
| `NOT_APPLICABLE_SECTOR` | n/m | For example gross margin for a bank (§4.5). |
| `FOREIGN_PRICE_BASIS` | n/m | A foreign filer whose share basis or currency doesn't match the US price (until F20). |
| `INSUFFICIENT_HISTORY` | — | For example fewer than 4 quarters, or fewer than 252 price sessions. |
| `STALE_DATA` | — (with a STALE badge) | The inputs are older than the freshness limit. |
| `NO_INTEREST_EXPENSE` | n/m | No debt cost is reported. |
| `SMALL_PEER_GROUP` | — | A sector percentile was requested, but the sector has fewer than 5 companies in the universe. |
| `DERIVED_INPUT` | value plus ⓘ | Not a null: the value used a derived input (for example gross profit = revenue − COGS). |
| `ASSUMED_TAX_RATE` | value plus ⓘ | Not a null: ROIC used the 21% statutory rate (see the `roic` row). |

## 2.5 Filter comparators

| Comparator | Example | Notes |
|---|---|---|
| `gt` `gte` `lt` `lte` | ROIC ≥ 15% | Compared with a tolerance of 1e-9 |
| `between` | P/E between 8x and 20x | Inclusive |
| `eq` `neq` `in` | sector in [Technology, Industrials] | Categorical only |
| `is_null` `not_null` | Has a dividend yield | |
| `pct_rank_gte` / `pct_rank_lte` | Gross margin in the top 30% *of its sector* | `within`: `universe` or `sector`. Percentiles are computed **after universe filters, before other filters**. |
| `vs_sector_median_gte` / `_lte` | Operating margin ≥ sector median + 5 pp | For `frac` and `pp` units this is a difference; for others it's a ratio |

**Missing values:** each filter has `missing: "fail"` (default) or `"pass"`. The sieve counts companies removed *because of missing data* separately, so you can see when a filter is cutting on coverage rather than on substance.

## 2.6 Ranking

- **`percentile_composite` (default):**
  1. For each factor, take the direction-aware percentile within the ranking scope (`universe` or `sector`).
  2. Average the percentiles, weighted, over the factors that are present.
  3. If present factor weight is below `min_factor_coverage` (default 0.7), the score is null with `MISSING_INPUT`.
  4. Percentiles are computed on raw values, so outliers can't distort them. No winsorizing is needed for ranking.
- **`rank_sum`:** the sum of ordinal ranks, with the lowest sum best. This is Greenblatt's method.
- **Output:** `rank_score` plus `factor_contributions` per company, so the UI can show "ROIC contributed 0.41, FCF yield 0.33".
- **Tie-break:** ticker ascending, so output is deterministic.

## 2.7 Sieve and near misses

- **Sieve:** a sequential count after the universe step, then after each **top-level AND** filter in the user's order. An OR group counts as one step. Each step records `remaining`, `removed` and `removed_missing`.
- **Binding filter:** the step with the largest `removed`. The UI highlights it.
- **Near misses:** companies that pass the universe and **fail exactly one** top-level filter. Up to 25 are shown, sorted by how close they came: `|value − threshold| / |threshold|`, or the percentile gap. Each shows the failed filter, its value and the threshold.

## 2.8 Presets

Every preset is a JSON file in `config/presets/` with `name`, `summary`, `how_to_read`, `source`, `screen`. **Presets may use only P0 metrics**, so all 12 work in the MVP. Thresholds are starting points. WT-10 checks each one on real data, so it returns a workable list: not 0 names, not 2,000.

| id | Preset | Core logic (starting thresholds) | Source / lineage |
|---|---|---|---|
| `magic-formula` | Magic Formula | Exclude financials and utilities. Market cap ≥ $1B. `rank_sum` of `ebit_ev` and `greenblatt_roc`. Show the top 30 | Greenblatt, *The Little Book That Beats the Market* (2005) |
| `piotroski-value` | Piotroski value | `pb` in the cheapest 20% of the universe, `piotroski_f` ≥ 8 | Piotroski (2000), *Journal of Accounting Research* |
| `quality-compounders` | Quality compounders | `roic` ≥ 15%, `gross_margin` ≥ 40%, `revenue_cagr_3y` ≥ 8%, `net_debt_to_ebitda` ≤ 2 (missing passes), `fcf_margin` ≥ 10%. Ranked by roic and fcf_yield | Common quality-investing heuristics |
| `qarp` | Quality at a reasonable price | `roic` ≥ 12%, `fcf_yield` ≥ 4%, `operating_margin` in the top 40% of its sector | Common heuristic |
| `net-nets` | Graham net-nets | `ncav_to_mcap` ≥ 1.5 (that is, price ≤ ⅔ of NCAV). Includes a liquidity warning | Graham, *Security Analysis* / *The Intelligent Investor* |
| `shareholder-yield` | Shareholder yield | `shareholder_yield` ≥ 5%, `fcf_yield` > 0 | Faber, *Shareholder Yield* (2013). Glint's version excludes debt paydown, and the preset says so |
| `cash-rich-smallcaps` | Cash-rich small caps | Market cap $300M–$2B, `cash_to_mcap` ≥ 30%, `fcf_margin` > 0 | Heuristic |
| `margin-inflection` | Margin inflection | `operating_margin_change_yoy` ≥ +5 pp, `revenue_growth_yoy` > 0, `operating_margin` > 0 | Turnaround heuristic |
| `rule-of-40` | Rule of 40 (software) | Sector Technology, `rule_of_40` ≥ 40%, `revenue_ttm` ≥ $100M | SaaS industry heuristic |
| `dividend-durability` | Dividend durability | `dividend_yield` ≥ 3%, `fcf_payout_ratio` ≤ 70%, `net_debt_to_ebitda` ≤ 3, `dps_no_cut_5y` = true | Heuristic |
| `dilution-watch` | Dilution watch (red flags) | `share_count_change_yoy` ≥ 10% OR `sbc_to_revenue` ≥ 15% | Risk screen, not a buy list |
| `accruals-risk` | Accruals risk (red flags) | `accruals_ratio` in the top 10% of the universe AND `cash_conversion` < 0.5 | Sloan (1996), *The Accounting Review* |

Presets never claim returns. `how_to_read` explains what the screen looks for and what it misses.

## 2.9 Company drawer (quick view)

It opens from any result row:

- **Header:** name, tickers (all classes), exchange, sector (SIC description), filer type, fiscal year end and the "as of" stamps.
- **Key metrics:** grouped by category. Every cell has a tooltip with the formula, inputs and period, plus the null reason where there is one.
- **Sparklines:** revenue, operating margin, FCF and share count. These cover the last 10 FYs plus the last 12 TTM points.
- **Flags:** shown as questions, with evidence.
- **Sources:** the accession numbers of the filings used, linked to `https://www.sec.gov/Archives/edgar/data/<cik>/<accession-no-dashes>/`.
- **Why it passed:** each filter, with the company's value and its sector percentile.
- **P2:** an "Open in Taproot" link, if `TAPROOT_URL` is set.

## 2.10 Flags (questions, not verdicts)

Thresholds live in `config/thresholds.yaml`.

| Flag id | Trigger (starting threshold) | Question shown |
|---|---|---|
| `dilution` | `share_count_change_yoy` ≥ 5% | "Share count is up X% in a year. What's driving the dilution?" |
| `earnings_without_cash` | NI > 0 and CFO < 0 for 2 consecutive FYs | "Profits are reported but operating cash flow is negative. Why is cash lagging earnings?" |
| `receivables_outpacing` | DSO up ≥ 20% YoY while revenue growth is < 10% | "Customers are taking longer to pay. Is revenue quality changing?" |
| `inventory_build` | Inventory growth exceeds revenue growth by ≥ 20 pp | "Inventory is growing much faster than sales. Is demand slowing?" |
| `goodwill_heavy` | `goodwill_to_assets` ≥ 50% | "Over half the assets are goodwill and intangibles. How were the acquisitions priced?" |
| `thin_coverage` | `interest_coverage` < 2x | "EBIT covers interest less than twice. How exposed is it to rates or a downturn?" |
| `stale_filing` | `days_since_filing` > 15 months, for the annual report | "The latest annual report is over 15 months old. Is the company late or delisting?" |
| `late_filer` | NT 10-K or NT 10-Q in the last 12 months | "The company filed a late-filing notice. What delayed it?" |
| `negative_equity` | equity ≤ 0 | "Equity is negative. Is that buybacks or accumulated losses? (P/B and ROE are n/m.)" |
| `heavy_sbc` | `sbc_to_revenue` ≥ 15% | "Stock comp is over 15% of revenue. What are FCF and margins after SBC?" |
| `restated` (P1) | A past period's value changed in a later filing by > 1% | "Prior figures were revised. What changed?" |
| `fy_change` | Fiscal year end changed in the last 2 years | "Fiscal year end changed. Are periods comparable?" |

## 2.11 Data freshness

Every page shows: `Fundamentals: SEC bulk file of <date, 03:00 ET> · Prices: close of <date> · Build <id, timestamp>`. Each company shows its latest filing date. Price-tier cells get a tooltip with the price date.

## 2.12 Export and sharing

- **CSV:** visible columns, plus `as_of_fundamentals`, `as_of_prices` and `notes` (null reasons). The filename is `glint-<screen-slug>-<YYYY-MM-DD>.csv`.
- **URL:** the full Screen JSON is compressed into a `?s=` parameter (lz-string). Opening the link restores the screen exactly.

## 2.13 Natural-language screens (v2, WT-13)

Example: "profitable small-cap semis with net cash and rising margins" → Claude → Screen JSON → shown as **editable filter chips**. It runs only after you press Apply.

**Guardrails:**

- Claude sees only metric ids, names, units and definitions from the registry.
- The output is validated against the Screen schema. Unknown ids are rejected, with one retry, then a clear failure.
- Claude never supplies numbers about companies.
- Unit sanity: "margin above 20%" must become `0.20`, and the eval set checks this.
- The feature is hidden when `ANTHROPIC_API_KEY` isn't set.

## 2.14 Saved screens, watchlists, diffs (v1, WT-12)

- Saved screens and watchlists live in `data/user.duckdb`, which the pipeline never touches.
- **Run history:** each saved screen keeps its results per build.
- **Diff:** "since last run: +4 entered, −2 left". Each change shows *which* filter changed state.
- **Watchlist view:** your tickers with their flags and the metric changes since you added them.

## 2.15 Why there are no backtests in the MVP

An honest backtest needs three things the MVP doesn't have:

1. **Point-in-time fundamentals.** You may only use facts *filed* before each test date. Companyfacts includes a `filed` date, so this is possible but non-trivial.
2. **Delisted companies.** The current ticker file drops dead companies. Leaving them out is **survivorship bias**, and it makes every value screen look better than it was.
3. **Prices for delisted tickers.** The free tiers mostly don't have them.

**The plan:**

- Archive the full metric snapshot **every build from day one** (F17). In 6–12 months you'll have genuine point-in-time history for free.
- WT-14 runs a research spike on rebuilding history from `filed` dates and writes up whether a credible backtest is possible.
- Until then, the UI never shows "this screen returned X%".

---

# Part 3: UX and design

## 3.1 Pages

| Route | Purpose |
|---|---|
| `/` | The screener: universe bar, filter panel, sieve, results, near misses, drawer |
| `/presets` | Preset gallery with a card per preset (summary, how to read, source, "Open") |
| `/metrics` | Metric dictionary, generated from `config/metrics.yaml`: search, category tabs, a formula and inputs for each metric, and a worked example on a real ticker |
| `/company/[ticker]` | Full-page version of the drawer (shareable) |
| `/about` | Methodology, data sources and tiers, limits, survivorship disclaimer, "not investment advice" |
| `/saved` (v1) | Saved screens, run history, diffs, watchlists |

## 3.2 Main screen layout (wireframe)

```
┌──────────────────────────────────────────────────────────────────────────────────────┐
│ ◆ GLINT  [US · NYSE+Nasdaq · ex-SPAC/funds · ≥$300M · ≥$1M/day ▾]  [Presets ▾]  [⤓] [🔗] │
│ Fundamentals: SEC file of <date> 03:00 ET · Prices: close <date> · Build <id>          │
├──────────────────────┬───────────────────────────────────────────────────────────────┤
│ FILTERS          [+] │ SIEVE  Universe N₀ ─▶ ROIC N₁ ─▶ FCF yld N₂ ─▶ ND/EBITDA N₃ ─▶ ◆ N │
│ ┌──────────────────┐ │        (binding filter highlighted; "−k missing" shown per step) │
│ │ ROIC  ≥ 15%    ✕ │ ├───────────────────────────────────────────────────────────────┤
│ │ ▁▂▅█▆▃▂▁ ▲ hist  │ │ #  Ticker  Name          Sector     Mkt cap   ROIC  FCF yld  … ⚑ │
│ └──────────────────┘ │ 1  ····    ············  ·········  ·······   ····  ·····    2 │
│ ┌──────────────────┐ │ 2  ····    ············  ·········  ·······   ····  ·····    0 │
│ │ FCF yield ≥ 5%   │ │ …  (virtualized rows; "—" missing, "n/m" not meaningful)       │
│ └──────────────────┘ │                                                               │
│ ┌ OR ──────────────┐ │                                                               │
│ │ Rev growth ≥ 5%  │ │                                                               │
│ │ Op margin Δ ≥+2pp│ │                                                               │
│ └──────────────────┘ ├───────────────────────────────────────────────────────────────┤
│ RANK BY              │ NEAR MISSES (failed exactly one filter) ▸ 23                   │
│ ROIC ······ 50%      │  ···· failed FCF yield: 4.8% vs ≥ 5.0%                         │
│ FCF yield · 50%      │                                                               │
│ within: universe ▾   │                                                               │
└──────────────────────┴───────────────────────────────────────────────────────────────┘
          Educational tool. Not investment advice.          [Drawer slides in from the right ▶]
```

## 3.3 Interaction rules

**Number formatting.** This is centralized in one `format.ts`, so nothing else formats numbers.

| Unit | Format |
|---|---|
| `frac` | `15.2%` |
| `pp` | `+2.3 pp` |
| `x` | `14.2x` |
| `usd` | `$1.24B` / `$312M` |
| `days` | `47 d` |
| `score` | `7/9`, or 2 decimal places |

Tables use tabular numerals.

**Null display.** A missing value shows "—" and a not-meaningful one shows "n/m". Both have a tooltip naming the reason code in plain English.

**Threshold input:**

- You type in display units ("15" for 15%). The UI converts to a fraction exactly once, in `units.ts`.
- A histogram of the metric's distribution in the current universe sits under the input, with the threshold marker and a "N companies pass" counter.

**Keyboard:**

| Key | Action |
|---|---|
| `/` | Focus metric search |
| `f` | Add a filter |
| `Esc` | Close the drawer |
| `j` / `k` | Move between rows |
| `Enter` | Open the drawer |

**URL state.** Every change updates `?s=` (debounced), and the back button undoes a filter change.

**States:**

- **Loading:** a skeleton plus the sieve's previous counts, dimmed.
- **Empty result:** show the sieve and near misses, plus "Loosen the binding filter: <name>".
- **API down:** a clear banner. The last results are kept, greyed out.
- **No build yet:** "Run `glint refresh` first" with the command.

**Mock mode** (UI development, WT-05): a fixed amber banner reading "SYNTHETIC DATA: NOT REAL COMPANIES" on every page. All mock tickers start with `SYN`.

## 3.4 Visual direction (proposal, to be finalized in WT-05 → `docs/DESIGN.md`)

**Concept: "the sluice."** The market is a riverbed. Filters are sieve trays, and what survives catches the light. The sieve bar is drawn as stacked trays that narrow at each step, with counts on each tray. Results that newly entered since your last run get a single soft glint shimmer (once only, and never with reduced motion).

| Token | Use | Proposed value |
|---|---|---|
| `bg` | Page | Near-black slate `#0E1114` |
| `surface` | Panels | Wet stone `#171C21` |
| `surface-2` | Raised and hover | `#202830` |
| `line` | Dividers | `#2C343C` |
| `text` | Primary text | Quartz `#E8E6E1` |
| `text-muted` | Secondary | `#9AA3AB` |
| `accent` | Glints, focus, primary actions | Gold `#E3B341` |
| `accent-2` | Links, secondary | River teal `#3C8D93` |
| `pos` / `neg` | Up and down values | Green and red pairs tuned for color-blind safety. **Never color alone**: always a sign or arrow too |
| `warn` | Stale, mock banner | Amber |

- **Type:** a crisp grotesk for the UI (Geist or Inter), and a mono for formulas and tickers (Geist Mono or JetBrains Mono). Tabular numerals in all tables.
- **Density:** a compact/comfortable toggle. The default is compact, at 32 px rows.
- **Light theme:** required (quartz background, slate text, darker gold).
- **Motion:** 150–200 ms ease-out. Only the sieve and new-entrant glint animate, and `prefers-reduced-motion` turns both off.
- **Charts:** Recharts sparklines. The palette has to pass a color-blind check. No 3D, no gradients on data.

## 3.5 Accessibility

- Everything is reachable by keyboard, with visible focus rings in the accent color.
- Text meets 4.5:1 contrast against its surface.
- Tooltips can be opened from the keyboard and are announced. The table has proper `th` scope and sorts with `aria-sort`.
- No information depends on color alone.

---

# Part 4: Data

## 4.1 Sources and tiers

| Tier | Source | What it gives | Access rules | Refresh |
|---|---|---|---|---|
| 1 | SEC `companyfacts.zip` (`https://www.sec.gov/Archives/edgar/daily-index/xbrl/companyfacts.zip`) | All XBRL facts for all filers (us-gaap, ifrs-full, dei) | No key. **A User-Agent with contact details is required.** The ceiling is **10 req/s**; this is one download | Rebuilt nightly, about 03:00 ET |
| 1 | SEC `submissions.zip` (`https://www.sec.gov/Archives/edgar/daily-index/bulkdata/submissions.zip`) | Company metadata (SIC, state, fiscal year end, tickers, exchanges) and filing history (forms, dates, accession numbers) | As above | Nightly |
| 1 | SEC `company_tickers_exchange.json` | CIK ↔ ticker ↔ exchange | As above | Daily |
| 1 | SEC per-company APIs (`data.sec.gov/api/xbrl/companyfacts/CIK##########.json`, `.../submissions/CIK##########.json`) | Used **only** for test fixtures and spot checks, never for the full universe | Through the gateway, ≤ 8 req/s | On demand |
| 2 | **Massive** (formerly Polygon.io; renamed 30 Oct 2025) grouped-daily bars | OHLCV for every US ticker on one date in **one call**, plus splits | Free "Stocks Basic": **5 calls/min**, end-of-day only. Past days are available after midnight ET, and the current day returns 403. Check the history depth on your plan | Daily |
| 2 (fallback) | `yfinance` (unofficial Yahoo wrapper) | Daily history per ticker | No key. Unofficial, can rate-limit or break. Personal and educational use only | Daily |

**Rules:**

- Tier 1 numbers are never overwritten by tier 2.
- Price-based metrics always show the price date.
- A price-provider failure makes price-tier metrics null (`MISSING_INPUT: price`). **It never stops the screen running on fundamentals.**

**Backfill arithmetic (free Massive plan):**

- One trading year is about 252 grouped-daily calls, which takes about 51 minutes at 5 calls a minute.
- Run the backfill once, overnight. After that, 1 call a day.

## 4.2 Pipeline

```
           ┌────────────────────┐  ┌────────────────────┐  ┌───────────────────┐
download → │ companyfacts.zip   │  │ submissions.zip    │  │ tickers_exchange  │   GLINT_RAW_DIR/sec/<date>/
           └─────────┬──────────┘  └─────────┬──────────┘  └─────────┬─────────┘
extract  →   facts_raw (parquet;    companies (meta, filings,   ticker map (canonical
             whitelisted tags only) SIC→sector, kinds)          symbols, share classes)
                     │                       │                        │
normalize →  financials (FY / Q / TTM / instant series per line item, with source tag + accession)
                     │
prices   →   prices_daily (grouped daily) → price_stats (returns, 52w, vol, ADV)
                     │
metrics  →   metrics_snapshot (wide: 1 row per company) + metric_notes + metric_history
             + flags + quality  →  archive snapshot to GLINT_RAW_DIR/snapshots/date=<d>/
                     │
publish  →   data/builds/<build_id>.duckdb  →  data/current.json points to it (atomic swap)
                     │
serve    →   FastAPI (read-only connection) → Next.js UI
```

## 4.3 XBRL normalization rules (the hard part; WT-03 owns it)

1. **Identify periods by `start`/`end` dates, never by `fy`/`fp`.** In companyfacts, `fy` and `fp` describe the *filing* a fact appeared in, not the period it measures. A FY2025 10-K also carries FY2024 and FY2023 comparatives tagged `fy=2025`.
2. **Classify each duration by its length in days:**

   | Length | Class |
   |---|---|
   | 80–100 | Quarter |
   | 170–190 | Half year |
   | 260–285 | 9 months |
   | 350–380 | Fiscal year (covers 52/53-week years) |

   Instants are balance-sheet items.
3. **Deduplicate.** The same `(line item, start, end)` appears in many filings.
   - The **current view** keeps the value from the latest `filed` filing, which picks up restatements.
   - Store the earliest-filed value as well (`first_filed_value`, `first_filed_date`). This feeds the restatement flag (F21) and future point-in-time work.
4. **Tag precedence.** Each line item has an ordered tag list (Appendix B). Per company and period, use the highest-priority tag that has a value. Record `source_tag` and `source_accn`.
   - Coverage reports show which tags are doing the work.
   - Never sum alternative tags.
5. **Discrete quarters:**
   - Use 3-month facts where they exist.
   - Otherwise derive Q2 = H1 − Q1 and Q3 = 9M − H1.
   - **Q4 = FY − 9M** (Q4 is never filed on its own).
   - Mark derived quarters `derived=true`.
6. **TTM for flows:**
   - TTM is the sum of the last 4 discrete quarters, which must have contiguous end dates. If any is missing, TTM is null (`INSUFFICIENT_HISTORY`).
   - If the latest period is a fiscal year, TTM = FY.
   - Check: TTM at a fiscal year end must equal FY within 0.5%, or log a warning.
7. **Instants:** use the value at the latest period end (MRQ). For averages, use the instant nearest to one year earlier (within ±45 days).
8. **Sign conventions:** capex, dividends and buybacks are tagged as **positive payments**, so subtract them explicitly. Losses are negative. Write a test for each.
9. **Derived line items** (each flagged `DERIVED_INPUT`):

   | Item | Derivation |
   |---|---|
   | `gross_profit` | revenue − cost_of_revenue |
   | `total_liabilities` | `LiabilitiesAndStockholdersEquity` − `StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest`. `Liabilities` is often untagged. |
   | `total_debt` | debt_current + debt_noncurrent. If only `LongTermDebt` exists, it already *includes* the current portion, so don't add `LongTermDebtCurrent` on top. Operating lease liabilities are **excluded** from debt; this is a stated definition. |
   | `ebitda` | operating_income + D&A from the cash-flow statement |
   | `fcf` | cfo − capex |

10. **Units:**
    - Monetary facts carry an ISO currency unit (`USD`, `TWD`, `EUR`…). EPS is `USD/shares` and share counts are `shares`.
    - Reject a fact whose unit doesn't match the line item's expected kind.
    - The reporting currency is the most common currency on revenue facts.
11. **Share count** (for market cap), in priority order:
    1. `dei:EntityCommonStockSharesOutstanding`, the latest cover-page value, with its date.
    2. `us-gaap:CommonStockSharesOutstanding`.
    3. `WeightedAverageNumberOfDilutedSharesOutstanding`, with note `DERIVED_INPUT`.

    **Multi-class companies** (GOOG/GOOGL, BRK.A/BRK.B):
    - WT-01 must check what companyfacts actually contains for them. Per-class cover-page values may be dimensional and so missing from the API.
    - MVP rule: if a single total is available and classes trade at about the same price, use total × primary price. Otherwise use a manual entry in `config/share_classes.yaml` (class, conversion ratio, reason).
12. **Splits:** if a split happened between the share-count date and the price date, the market cap is wrong. Detect it using the provider's split data and either adjust the shares (stating the ratio) or null with a note.
13. **Foreign filers (20-F/40-F):**
    - These are often IFRS (`ifrs-full`) and may report in non-USD currency, while the US listing may be an ADR that represents N ordinary shares.
    - **MVP:** fundamentals-only metrics (margins, growth, returns, health) are fine. Price-based metrics are null with `FOREIGN_PRICE_BASIS`, *unless* the reporting currency is USD and the listed shares are the ordinary shares.
    - **v1 (F20):** FX rates plus an ADR ratio table.
14. **Fiscal year changes:** detect a fiscal-year-end change from `submissions` and the duration pattern. Never build a TTM that straddles a transition period. Flag `fy_change`.

## 4.4 Sectors

- Glint uses the **SIC code** from SEC `submissions`, mapped into Glint sectors via `config/sectors.yaml` (Appendix C).
- This is **not GICS**, which is licensed by MSCI/S&P. The UI says "Sector (SIC-based)".
- SIC codes are assigned at registration and can be stale, so `config/sector_overrides.yaml` allows a manual override (`ticker → sector`, with a reason). Every override shows up in the methodology page.

## 4.5 Applicability matrix (n/m rules)

| Metric group | Banks | Insurance | Capital Markets | REITs | Utilities | Foreign (MVP) |
|---|---|---|---|---|---|---|
| Gross margin, DIO/DPO/CCC | n/m | n/m | n/m | ok | ok | ok |
| EV-based (EV/EBIT, EBIT/EV, EV/EBITDA, EV/Sales), net debt/EBITDA | n/m | n/m | n/m | ok (note: FFO not available) | ok | n/m* |
| Current/quick ratio | n/m | n/m | n/m | ok | ok | ok |
| ROIC, Greenblatt ROC | n/m | n/m | n/m | ok | ok | ok |
| Altman Z | n/m | n/m | n/m | n/m | ok | n/m* |
| Piotroski F | n/m | n/m | ok | ok | ok | ok |
| P/E, P/B, ROE, dividend metrics | ok | ok | ok | ok (note: P/E is a weak REIT measure) | ok | n/m* |

\* Until F20 lands. The matrix lives in `config/metrics.yaml` (`applicability`) and is enforced in WT-06.

## 4.6 Data quality

- **`data_coverage`:** the share of 20 core line items present.
  - Flows: revenue, cost_of_revenue, operating_income, pretax_income, income_tax, net_income, cfo, capex, d&a, sbc.
  - Instants: cash, current_assets, total_assets, current_liabilities, total_liabilities, total_debt, equity, receivables, inventory, shares_outstanding.
- **`days_since_filing`** and the STALE badge.
- **Audit rules** (`glint audit`, WT-06) print outliers for review and never auto-fix them. Examples:
  - Gross margin outside [−1, 1]
  - Market cap > $6T
  - Revenue TTM ≠ FY at a fiscal year end
  - Equity jumps of more than 10x
  - Share count jumps of more than 3x without a split
- **Run report** (WT-07): coverage per line item compared with the previous build. A drop of more than 2 pp is a warning.

## 4.7 Storage (DuckDB + Parquet)

- **Raw data** lives in `GLINT_RAW_DIR` (default `~/GlintData/raw`), outside the repo, shared by every worktree.
- **Builds** live per checkout in `GLINT_DB_DIR` (default `./data`).
- **User data** is `data/user.duckdb`, which the pipeline never touches.

| Table | Key | Columns (main) |
|---|---|---|
| `companies` | cik | name, tickers[], primary_ticker, exchange, sic, sic_description, sector, state_of_inc, fiscal_year_end, filer_category, kind (operating/spac/fund/shell), is_foreign_filer, taxonomy, reporting_currency, last_annual_date, last_quarterly_date, nt_filing_12m, fy_end_changed |
| `facts_raw` (parquet) | — | cik, taxonomy, tag, unit, start, end, val, accn, fy, fp, form, filed, frame |
| `financials` | cik, line_item, basis, period_end | period_start, value, unit, source_tag, source_accn, filed, first_filed_value, first_filed_date, derived |
| `prices_daily` (parquet) | ticker, date | open, high, low, close, volume, vwap |
| `price_stats` | ticker, as_of | close, return_1m…12m, momentum_12_1, high_52w, pct_from_52w_high, volatility_1y, avg_dollar_volume_3m, history_days |
| `metrics_snapshot` | cik | as_of_fundamentals, as_of_prices, ticker, name, sector, kind, + one column per metric id |
| `metric_notes` | cik, metric_id | code, message |
| `metric_history` | cik, metric_id, basis, period_end | value |
| `flags` | cik, flag_id | question, evidence (json) |
| `pipeline_runs` | run_id | started, finished, status, stage_durations (json), counts (json), source_timestamps (json), warnings (json) |
| `user.saved_screens` (v1) | id | name, screen_json, created, updated |
| `user.screen_runs` (v1) | screen_id, build_id | tickers[], counts |
| `user.watchlists` (v1) | id, ticker | added_at, note |

**Schema versioning:** `contracts/db.py` holds `DB_SCHEMA_VERSION`. A build records it. If the API finds a mismatch, it refuses to serve the build and says "rebuild".

## 4.8 Refresh schedule

- The SEC bulk files are rebuilt about **03:00 ET**, which is usually 08:00 London (07:00 in the week or two when US and UK clocks change on different dates).
- Massive serves the prior day's bars from just after midnight ET.
- **Schedule the refresh at 09:15 London** (launchd on your Mac, WT-07, optional). Manual `glint refresh` always works.
- **Runtime targets** (to measure, then record the real numbers):

  | Run | Target |
  |---|---|
  | Cold full build (excluding the first price backfill) | ≤ 30 min |
  | Warm nightly | ≤ 10 min |
  | Rebuild from raw without downloading | ≤ 5 min |

## 4.9 Licensing and use

- SEC data is public. Respect the fair-access policy: User-Agent, rate limits, and bulk files over per-company scraping.
- **Massive and Yahoo data is licensed for *your* use.** Before sharing Glint with Nexus members or hosting it (WT-15), read the provider's terms on display and redistribution. Upgrade or switch provider if you need to.
- Don't commit price data or bulk SEC files to git. Small trimmed fixtures are fine.

---

# Part 5: Architecture and tech stack

## 5.1 Stack decision

**The decision:** a Python data engine with a FastAPI API, and a Next.js (TypeScript) UI, in one monorepo.

| Layer | Choice | Why |
|---|---|---|
| Env and deps | **uv** (`pyproject.toml` + lockfile) | Fast and reproducible. It's your Python default. |
| Warehouse and transforms | **DuckDB** + **Parquet** | Embedded and very fast for analytics. SQL window functions handle percentiles and sector medians. No server to run. |
| Dataframes | **polars** (no pandas in engine code) | Fast and strict about types. One dataframe library, not two. |
| Validation and contracts | **pydantic v2** (+ pydantic-settings) | One source of truth that generates JSON Schema and OpenAPI. |
| HTTP | **httpx** + **tenacity** + **aiolimiter** | The SEC gateway: User-Agent, throttle, retries. |
| Parsing | **orjson** | Streaming thousands of JSON files out of the zip. |
| CLI | **typer** + **rich** | A CLI per feature, with readable tables in the terminal. |
| API | **FastAPI** + uvicorn | Typed, and generates OpenAPI automatically. |
| Search | **rapidfuzz** | A fuzzy fallback after exact and prefix matches. |
| Quality | **ruff**, **pyright (strict)**, **pytest** | Same bar as Taproot. |
| UI | **Next.js (App Router) + React + TypeScript strict** (`noUncheckedIndexedAccess`), **Tailwind** with tokens | Your proven web stack from Taproot. |
| UI data | **openapi-typescript** + **openapi-fetch**, **TanStack Query**, **TanStack Table + Virtual**, **Recharts**, **lz-string** | Types are generated from the API contract, so they never drift. Virtualized tables handle thousands of rows. |
| UI tests | **Vitest**, **Playwright** | Unit plus end-to-end. |
| LLM (v2) | **anthropic** SDK, with the model set by an env var | NL screens only. |

**Alternatives I rejected:**

- **Streamlit only.** It's fastest to start, but it can't deliver the table UX, URL state or design quality you'll want. It also hits a ceiling quickly.
- **All TypeScript, like Taproot.** It works, but bulk XBRL processing and analytics are much more natural in Python with DuckDB and polars.

**The honest trade-off:** two toolchains (uv and npm) mean more setup and two CI jobs. The contract-generation step (5.3) is what keeps that manageable.

## 5.2 Repo layout

```
glint/
├── CLAUDE.md                     # conventions, commands, gotchas (Appendix A)
├── README.md                     # quickstart
├── Makefile                      # setup, check, test, contracts, dev, refresh
├── .env.example                  # every variable, commented
├── .worktreeinclude              # .env, web/.env.local → copied into new worktrees
├── .gitignore                    # data/, .env*, .venv, node_modules, web/.next, .claude/worktrees/
├── .github/workflows/ci.yml
├── config/
│   ├── metrics.yaml              # metric registry (ids, defs, units, applicability, status)
│   ├── concepts.yaml             # line item → ordered XBRL tags (Appendix B)
│   ├── sectors.yaml              # SIC ranges → Glint sectors (Appendix C)
│   ├── sector_overrides.yaml
│   ├── share_classes.yaml
│   ├── thresholds.yaml           # flag thresholds, audit rules, freshness limits, tolerances
│   └── presets/*.json
├── contracts/
│   ├── openapi.json              # GENERATED from FastAPI — never hand-edit
│   └── screen.schema.json        # GENERATED from pydantic
├── engine/
│   ├── pyproject.toml  uv.lock
│   ├── glint/
│   │   ├── cli.py                # registers all sub-apps (pre-wired in WT-00)
│   │   ├── core/                 # settings, paths, errors, logging, http gateway, cache, filelock
│   │   ├── contracts/            # pydantic: screen DSL, api models, metric defs, enums, db DDL
│   │   ├── ingest/sec/           # WT-01
│   │   ├── universe/             # WT-01
│   │   ├── ingest/prices/        # WT-02
│   │   ├── financials/           # WT-03
│   │   ├── screen/               # WT-04
│   │   ├── metrics/  flags/  quality/   # WT-06
│   │   ├── pipeline/             # WT-07
│   │   ├── api/                  # WT-08 (routers pre-wired in WT-00)
│   │   ├── fixtures/             # WT-00 (real trimmed fixtures + synthetic generator)
│   │   └── smoke/                # WT-09
│   └── tests/
│       ├── fixtures/sec/*.json   # real, trimmed, committed
│       ├── golden/golden_values.csv
│       └── <module>/test_*.py
├── web/
│   ├── package.json
│   ├── src/app/…                 # routes
│   ├── src/components/…
│   ├── src/lib/api/types.ts      # GENERATED from contracts/openapi.json
│   ├── src/lib/{format,units,url}.ts
│   ├── mocks/                    # synthetic JSON for mock mode
│   └── e2e/                      # Playwright
├── docs/
│   ├── SPEC.md                   # Parts 1–7 of this plan
│   ├── DESIGN.md
│   ├── methodology.md
│   ├── metrics.md                # GENERATED from config/metrics.yaml
│   ├── STATUS.md                 # worktree tracker (Part 8.9)
│   ├── decisions/                # one file per worktree: WT-00.md … + CONTRACTS.md
│   └── worktrees/                # WT-00-foundation.md … (Part 9 briefs)
└── data/                         # gitignored: builds/, current.json, user.duckdb
```

## 5.3 Contracts (what parallel work depends on)

**Contract-first is the whole trick that makes parallel worktrees possible.** WT-00 defines these, and changing them needs the protocol in §8.6.

| Contract | Lives in | Consumers |
|---|---|---|
| Screen DSL (pydantic) → `contracts/screen.schema.json` | `engine/glint/contracts/screen.py` | 04, 05, 08, 10, 12, 13 |
| API request and response models → `contracts/openapi.json` → `web/src/lib/api/types.ts` | `engine/glint/contracts/api.py` | 05, 08, 09 |
| Metric definition model plus the registry file | `contracts/metrics.py` + `config/metrics.yaml` | 04, 05, 06, 10 |
| Enums: `LineItem`, `Sector`, `Kind`, `NoteCode`, `Unit`, `Basis`, `Tier` | `contracts/enums.py` | everyone |
| DB DDL plus `DB_SCHEMA_VERSION` | `contracts/db.py` | 01, 02, 03, 06, 07, 08 |
| Stage interface (`Stage`, `StageResult`, `BuildContext`) | `contracts/pipeline.py` | 01, 02, 03, 06, 07 |

`make contracts` regenerates the JSON Schema, the OpenAPI and the TypeScript types. CI fails if regenerating produces a diff.

## 5.4 Screen DSL (v1)

```json
{
  "dsl_version": 1,
  "name": "Quality at a fair price",
  "universe": {
    "exchanges": ["NYSE", "Nasdaq", "NYSE American"],
    "sectors_include": [],
    "sectors_exclude": ["Banks", "Insurance"],
    "exclude_kinds": ["spac", "fund", "shell"],
    "include_foreign_filers": true,
    "include_stale": false,
    "market_cap_min": 300000000,
    "market_cap_max": null,
    "avg_dollar_volume_min": 1000000
  },
  "filters": {
    "op": "and",
    "children": [
      { "metric": "roic", "cmp": "gte", "value": 0.15 },
      { "metric": "fcf_yield", "cmp": "gte", "value": 0.05 },
      { "metric": "net_debt_to_ebitda", "cmp": "lte", "value": 2.0, "missing": "pass" },
      { "metric": "gross_margin", "cmp": "pct_rank_gte", "value": 0.7, "within": "sector" },
      { "op": "or", "children": [
          { "metric": "revenue_growth_yoy", "cmp": "gte", "value": 0.05 },
          { "metric": "operating_margin_change_yoy", "cmp": "gte", "value": 0.02 }
      ]}
    ]
  },
  "rank": {
    "method": "percentile_composite",
    "within": "universe",
    "factors": [ { "metric": "roic", "weight": 0.5 }, { "metric": "fcf_yield", "weight": 0.5 } ],
    "min_factor_coverage": 0.7
  },
  "columns": ["ticker", "name", "sector", "market_cap", "roic", "fcf_yield", "net_debt_to_ebitda"],
  "sort": { "by": "rank_score", "dir": "desc" },
  "limit": 100,
  "near_misses": true
}
```

**Validation rules** (WT-00 defines them, WT-04 enforces them):

- Metric ids must exist in the registry with status `live`.
- Each comparator must be allowed for the metric's unit (no `in` on numbers, no `pct_rank` on `bool`).
- `between` takes `[lo, hi]` with lo ≤ hi.
- Groups nest at most 3 deep.
- Weights must be > 0.
- `limit` must be ≤ 1000.
- **All percentages are fractions.**

## 5.5 API

| Method | Path | Returns | Notes |
|---|---|---|---|
| GET | `/api/health` | `{status, build_id}` | |
| GET | `/api/meta` | As-of stamps, build id, universe counts, source timestamps, last run status | Drives the header |
| GET | `/api/metrics` | Registry (live metrics with definitions) | |
| GET | `/api/sectors` | Sectors with counts | |
| GET | `/api/presets`, `/api/presets/{id}` | Preset list and detail | |
| POST | `/api/screen` | `{as_of, universe_count, funnel[], total, results[], near_misses[], warnings[]}` | p95 < 300 ms |
| POST | `/api/screen/export` | CSV stream | |
| GET | `/api/distribution?metric=&within=&sector=` | Histogram bins plus percentiles for the current universe | For the threshold UI |
| GET | `/api/search?q=` | Ticker and name matches | exact → prefix → fuzzy |
| GET | `/api/companies/{ticker}` | Snapshot, notes, flags, history, sources, why-passed (if `screen` is passed) | 404 `UNKNOWN_TICKER`, 200 with `kind` for excluded kinds |
| GET | `/api/companies/{ticker}/history?metric=` | Series | |
| (v1) | `/api/screens…`, `/api/watchlists…` | CRUD, runs, diffs | WT-12 |
| (v2) | `POST /api/nl-screen` | Draft Screen JSON plus explanation | WT-13 |

**Error model:**

- Expected states return `{error: CODE, message}`:
  - 404 `UNKNOWN_TICKER`
  - 422 `INVALID_SCREEN`, with the field path
  - 503 `NO_BUILD` / `SCHEMA_MISMATCH`
- Only real failures return 500.
- Every response carries `build_id`.

## 5.6 Configuration (`.env.example`)

```bash
# Required by SEC fair-access policy: identify yourself with a contact address
GLINT_SEC_USER_AGENT="Glint research tool you@example.com"
GLINT_SEC_MAX_RPS=8                   # stay under SEC's 10 req/s ceiling

# Data locations
GLINT_RAW_DIR=~/GlintData/raw         # shared by all worktrees (downloads, prices, snapshots)
GLINT_DB_DIR=./data                   # per checkout (builds, current.json, user.duckdb)

# Prices
GLINT_PRICE_PROVIDER=massive          # massive | yfinance
MASSIVE_API_KEY=                      # optional; without it Glint falls back to yfinance and says so
MASSIVE_CALLS_PER_MIN=5               # free Stocks Basic plan

# Ports (override per worktree, see Part 8)
GLINT_API_PORT=8000
NEXT_PUBLIC_GLINT_API_URL=http://localhost:8000
NEXT_PUBLIC_GLINT_MOCK=0              # 1 = synthetic data with banner

# v2 only
ANTHROPIC_API_KEY=
GLINT_LLM_MODEL=
TAPROOT_URL=
```

The app must run in a degraded mode when optional keys are missing, and it must say why.

## 5.7 Cross-cutting rules

- **Single gateway per source.** Every SEC request goes through `core/http.py`, which handles the User-Agent, the throttle, retries on 429/5xx/network errors, and conditional GET with ETag/Last-Modified. Every price request goes through the `PriceProvider` interface. Nothing calls the network anywhere else.
- **Pure core, impure edges.** Period logic, metric formulas, the DSL compiler and ranking are pure functions with unit tests.
- **Scoped errors.** One failing source degrades its own metrics, never the whole build or page.
- **Logging:** structured, one line per stage with counts and duration. No print debugging in committed code.
- **File lock:** writers to `GLINT_RAW_DIR` take `raw.lock` (in `core/filelock.py`), so two worktrees can't download at once.
- **Determinism:** the same raw inputs produce byte-identical metric snapshots (stable sorts, no reliance on dict order). There's a test for it.

## 5.8 Testing strategy

| Layer | What | Where | In CI? |
|---|---|---|---|
| Unit | Period engine, TTM, every metric formula, DSL compiler, ranking, formatting and units (TS) | `engine/tests/*`, `web/src/**/*.test.ts` | ✅ |
| Fixture | Real, trimmed companyfacts and submissions for the test tickers (Appendix D) | `engine/tests/fixtures/sec/` | ✅ |
| Golden | Hand-verified values from filings (`ticker, item, period_end, expected, unit, accn, where_in_filing, verified_by, verified_on`), tolerance 0.5% | `engine/tests/golden/` | ✅ |
| Contract | Responses validate against OpenAPI; generated types are in sync | `engine/tests/api/`, CI step | ✅ |
| Property | Results always satisfy filters; sieve counts never increase; near misses fail exactly one filter | `engine/tests/screen/` | ✅ |
| Live (opt-in) | Real SEC and price calls, marked `@pytest.mark.live` | anywhere | ❌ (manual) |
| Audit | Distribution sanity checks on a full build | `glint audit` | ❌ (manual, each release) |
| Smoke | Every preset plus company lookups for the test tickers, on a real build; exits non-zero on failure | `glint smoke` | ❌ (manual, each release) |
| E2E | Playwright: load, apply a preset, open the drawer, export CSV, share URL | `web/e2e/` | ✅ against mock mode; ❌ against a real build |

**Tests never touch the network or real data directories.** Fixtures go in a temp dir per test.

## 5.9 CI (GitHub Actions)

On push and on PRs to `main`, three jobs run in parallel:

1. **engine:** `uv sync --frozen` → `ruff check` → `ruff format --check` → `pyright` → `pytest -m "not live"`
2. **web:** `npm ci` → `tsc --noEmit` → `eslint` → `vitest run` → `playwright test` (mock mode)
3. **contracts:** `make contracts` → `git diff --exit-code contracts/ web/src/lib/api/types.ts`

## 5.10 Performance budgets

| Thing | Budget |
|---|---|
| `POST /api/screen`, full universe, 10 filters, with near misses | p95 < 300 ms |
| `GET /api/companies/{t}` | p95 < 150 ms |
| UI: apply a filter → table updated | < 500 ms perceived |
| Table scroll, 2,000 rows | 60 fps (virtualized) |
| Peak memory during extraction | < 2 GB |

---

# Part 6: Roadmap and milestones

Sizes: **S** is about one focused Claude Code session plus review. **M** is 2–4 sessions. **L** is 5 or more. These are rough; record the real effort in `docs/STATUS.md` to calibrate.

| Milestone | Worktrees | Exit criteria |
|---|---|---|
| **M0 Foundation** | WT-00 (L) | CI green. Contracts, stubs, fixtures and synthetic data are merged. `glint --help` lists every command. |
| **M1 Data spine** | WT-01 (M), WT-02 (M), WT-03 (L) | `glint universe --summary`, `glint price AAPL` and `glint financials AAPL` are all correct on the test set. |
| **M2 Engine and shell** | WT-04 (M), WT-05 (L) | Screens run end to end in the UI on synthetic data (mock mode). |
| **M3 Real metrics and API** | WT-06 (L), WT-07 (M), WT-08 (M) | `glint refresh` builds a real snapshot, and the API serves it. |
| **M4 MVP v0.1** | WT-09 (M), WT-10 (S–M), WT-11 (M) | All §1.7 criteria are met. Tag `v0.1.0`. |
| **M5 v1** | WT-12 (M), WT-14 (M), F20/F21 follow-ups | Saved screens, diffs and history are in use. |
| **M6 v2** | WT-13 (M), WT-15 (M) | NL screens, and a hosted version only if Nexus needs it. |

**Critical path:** WT-00 → WT-03 → WT-06 → WT-07 → WT-09 → WT-11. Put your attention there first. Everything else fits around it.

**Rule:** don't start Wave 4 until you've used v0.1 for real for 2 weeks. That's how you'll know which v1 features actually matter.

---

# Part 7: Risks, failure modes and pre-mortem

*Pre-mortem: "It's March 2027 and Glint was abandoned. Why?"*

| # | Failure mode | How it shows up | Likelihood | Impact | Mitigation | Tripwire |
|---|---|---|---|---|---|---|
| R1 | **XBRL rabbit hole**: chasing 100% tag coverage | WT-03 runs past 3× its size estimate | High | High | Ordered tag lists, coverage reports, and acceptance at ≥ 90% core coverage. Null-with-reason is a valid outcome. | Coverage gains below 1 pp per session → stop and move on |
| R2 | **Silently wrong numbers** (units, signs, double-counted debt, wrong period) | A plausible but wrong ROIC in a Nexus pitch | Medium | Very high | Golden values, internal consistency checks (TTM = FY), `glint audit`, visible sources | Any golden failure blocks a merge |
| R3 | **Price provider breaks or changes terms** | Price metrics go null; yfinance gets blocked | Medium | Medium | The `PriceProvider` interface with two implementations, and screens that still run on fundamentals | Two consecutive failed price stages → switch provider |
| R4 | **Merge hell from parallel worktrees** | Long rebases; contracts changed in two places | Medium | High | Contract-first, an ownership map, pre-wired stubs, a cap of 3 active worktrees, daily rebase | Any rebase over 30 min → pause new worktrees |
| R5 | **Scope creep**: 16 worktrees and v2 features before the MVP is used | Lots of half-done branches | High | High | Waves are gates. The MVP is WT-00 to WT-11 only. Run the 2-week usage rule. | More than 3 open worktrees, or Wave 4 started before v0.1 |
| R6 | **Shallow reviews** because Claude writes fast | Bugs found weeks later | Medium | High | The acceptance checklist goes in the PR, a fresh-context review subagent runs, and you hand-check 2–3 numbers per PR | Two post-merge bugs from one worktree → add tests before continuing |
| R7 | **Financials and foreign filers ranked against everyone else** | Banks top an EV/EBIT screen | High (without the matrix) | Medium | The applicability matrix, `FOREIGN_PRICE_BASIS`, and a sector-relative option | Any n/m metric appearing in ranking output is a bug |
| R8 | **Survivorship and look-ahead misread as performance** | "This screen beat the market" | Medium | High | No backtests in the MVP, disclaimers, and snapshot archiving | Any returns claim in the UI or presets is a bug |
| R9 | **Performance and memory** on the full companyfacts file | Extraction takes over 1 hour or the Mac swaps | Medium | Medium | Stream from the zip, whitelist tags, write Parquet in batches, measure | Above 2× the budget → profile before adding features |
| R10 | **Stale data you don't notice** | Screens on last month's prices | Medium | Medium | As-of stamps everywhere, the STALE badge, and the run report in the header | Build older than 3 days → banner |
| R11 | **Lost user data** on a rebuild | Saved screens vanish | Low | High | `user.duckdb` is separate and the pipeline never opens it in write mode. A test enforces this. | — |
| R12 | **SEC throttling or blocking** | 403s from sec.gov | Low | Medium | The gateway with a User-Agent at ≤ 8 req/s, and bulk files rather than per-company calls | Any 403 → stop and check the User-Agent and rate |
| R13 | **Your time**: term, trips, applications | Weeks with no progress, and lost context | High | Medium | Every worktree is mergeable on its own, `docs/STATUS.md` holds where you were, and briefs are self-contained | — |
| R14 | **Ticker mapping errors** (BRK.B vs BRK-B, share classes) | Missing or duplicated companies | Medium | Medium | Canonical symbol rules, a share-class config, and an unmatched-ticker report | Unmatched NYSE/Nasdaq tickers above 5% |
| R15 | **Licensing** when sharing with Nexus | A terms breach | Low | Medium | Check the terms in WT-15 before any hosting | — |

---

# Part 8: Worktree playbook

In WT-00 this part gets copied to `docs/worktrees/README.md`. Every worktree prompt points to it.

## 8.1 How worktrees work in Claude Code

- **Start a session in a new worktree:** `claude --worktree <name>` (or `-w <name>`). Claude Code creates `.claude/worktrees/<name>/` on a new branch called `worktree-<name>`.
  - In the **desktop app**, pick the *worktree* option when you start a session in the Glint folder. It does the same thing.
- **Base branch:** by default the worktree branches from the remote default branch (`origin/main`). Claude Code only auto-fetches if the repo hasn't been fetched in 24 hours. So **always `git fetch origin` in the main checkout before starting a worktree**, otherwise you may branch from an old `main`.
- **Fresh checkout:** a new worktree has none of your gitignored files (`.env`, `node_modules`, `.venv`, `data/`).
  - A `.worktreeinclude` file at the repo root (gitignore syntax) copies listed gitignored files, such as `.env`, into every new worktree. WT-00 creates it.
  - You still need to run `make setup` in each new worktree.
- **Reopening:** running `claude --worktree <same-name>` again reopens it. To resume the conversation, use the `claude --worktree <name> --resume` command that Claude Code prints when you exit.
- **On exit:**
  - A clean worktree can be removed automatically. Named sessions ask first.
  - A worktree with changes or commits always asks before removing.
  - Manual removal: `git worktree remove .claude/worktrees/<name>`.
- **Isolation:** inside a worktree session, Claude Code blocks edits and git commands aimed at the main checkout. That protects `main`.
- **Approvals:** a "don't ask again" approval for a Bash command given in one worktree applies to all worktrees of the repo.
- **Subagents** can run in their own temporary worktrees (`isolation: worktree`). That's useful for subagents that *edit*. Those worktrees branch from the default branch, not from your worktree's `HEAD`, unless `worktree.baseRef` is `"head"`. So **review subagents should not use worktree isolation**: they only read, and they need to see your branch.

## 8.2 Golden rules

1. **Contracts first.** Nothing runs in parallel until WT-00 is merged. Contracts change only through §8.6.
2. **One worktree = one brief = one branch = one PR.** There's no "while I'm here" work. Unrelated fixes get their own small PR from `main`.
3. **Own your paths.** A worktree edits only the paths under **Owns** in its brief (§8.4). Anything else, stop and ask.
4. **`main` is always green.** Merge only when CI passes and every acceptance box is ticked with evidence.
5. **Rebase daily** onto `origin/main` while a worktree is open. Rebase again right before merging.
6. **No more than 3 active worktrees at once.** Your review attention is the bottleneck, not Claude.
7. **Decisions go in `docs/decisions/WT-NN.md`,** one dated line each: what you chose and why. Per-worktree files never conflict.
8. **Generated files are never hand-edited:** `contracts/*.json`, `web/src/lib/api/types.ts` and `docs/metrics.md`. Regenerate them with `make contracts` or `make docs`.
9. **Real numbers need a human check.** Every PR that produces financial numbers includes 2–3 values you checked against the filing yourself.

## 8.3 Waves and dependencies

```
Wave 0   WT-00 foundation  (on main — contracts, stubs, fixtures, CI)
            │
Wave 1   ┌──┴────────┬────────────┬──────────────┬──────────────┐
         WT-01        WT-02        WT-03          WT-04          WT-05
         sec-ingest   prices       normalize ★    screen-engine  web-ui
         (real SEC)   (real API)   (fixtures)     (synthetic)    (mock API)
            │            │            │               │              │
Wave 2      └─────┬──────┴─────┬──────┘               │              │
               WT-06 ★       WT-07 ★                WT-08            │
               metrics       pipeline               api              │
                  │       (merges after 06)           │              │
Wave 3            ├──────────────┬────────────────────┴──────────────┘
               WT-10          WT-09 ★ integration
               presets-method.   │
                  └───────┬──────┘
                       WT-11 ★ verify + release v0.1.0
                          │   (use it for 2 weeks)
Wave 4    WT-12 saved    WT-13 nl-screens    WT-14 history-pit    WT-15 deploy
★ = critical path
```

| WT | Name | Wave | Needs merged first | Builds against | Size |
|---|---|---|---|---|---|
| 00 | foundation | 0 | — | — | L |
| 01 | sec-ingest | 1 | 00 | Real SEC bulk files | M |
| 02 | prices | 1 | 00 | Real price provider | M |
| 03 | normalize ★ | 1 | 00 (its full-universe step waits for 01) | Committed fixtures | L |
| 04 | screen-engine | 1 | 00 | Synthetic snapshot | M |
| 05 | web-ui | 1 | 00 | Mock API (synthetic JSON) | L |
| 06 | metrics ★ | 2 | 01, 02, 03 | Real build from raw | L |
| 07 | pipeline ★ | 2 | 01, 02, 03; **merge after 06** | Stage stubs, then real stages | M |
| 08 | api | 2 | 04 | Synthetic DB, then real | M |
| 09 | integration ★ | 3 | 05, 06, 07, 08 | Real build | M |
| 10 | presets-methodology | 3 | 06 (08 for checking in the UI) | Real build | S–M |
| 11 | verify-release ★ | 3 | 09, 10 | Real build | M |
| 12 | saved-screens | 4 | 11 | — | M |
| 13 | nl-screens | 4 | 11 | — | M |
| 14 | history-pit | 4 | 11 | — | M |
| 15 | deploy-schedule | 4 | 11 | — | M |

**Suggested rounds (max 3 active):**

| Round | Worktrees |
|---|---|
| A | WT-03 ★, WT-01, WT-02 |
| B | WT-04, WT-05 (while round A finishes) |
| C | WT-06 ★, WT-07 ★, WT-08 |
| D | WT-09 ★ + WT-10, then WT-11 ★ |

## 8.4 Ownership map and hotspots

| Path | Owner | Others may… |
|---|---|---|
| `engine/glint/core/`, `engine/glint/contracts/`, `contracts/` | WT-00, then the §8.6 protocol | Read only |
| `engine/glint/ingest/sec/`, `engine/glint/universe/`, `config/sectors.yaml`, `config/sector_overrides.yaml`, `config/share_classes.yaml` | WT-01 | Read |
| `engine/glint/ingest/prices/` | WT-02 | Read |
| `engine/glint/financials/`, `config/concepts.yaml` | WT-03 | Read |
| `engine/glint/screen/` | WT-04 | Read |
| `web/` (except generated types) | WT-05, then WT-09, then 12/13/14 | — |
| `engine/glint/metrics/`, `flags/`, `quality/`, `config/thresholds.yaml`, the formula and status fields of `config/metrics.yaml` | WT-06 | WT-10 edits definition *wording* only, after 06 merges |
| `engine/glint/pipeline/`, `scripts/launchd/` | WT-07 | — |
| `engine/glint/api/` (routers) | WT-08 | WT-12/13 add their own routers |
| `engine/glint/smoke/`, `web/e2e/` (real-build specs) | WT-09 | — |
| `config/presets/*.json`, `docs/methodology.md`, `web/src/content/` | WT-10 | WT-04 commits 3 starter presets |
| `engine/tests/golden/`, `docs/release-notes.md`, `docs/known-limits.md` | WT-11 | Any worktree may *add* golden rows for its own items |
| `engine/glint/fixtures/`, `engine/tests/fixtures/` | WT-00 | Add new fixture tickers via `glint fixtures` only |

**Hotspots and how to avoid conflicts:**

| File | Rule |
|---|---|
| `engine/glint/cli.py` | WT-00 pre-registers every sub-app (`ingest`, `universe`, `financials`, `price`, `metrics`, `screen`, `refresh`, `serve`, `audit`, `smoke`, `fixtures`), each pointing at a stub module. Worktrees fill in **their own module**, never `cli.py`. |
| `engine/glint/api/app.py` | WT-00 pre-registers all routers as 501 stubs. WT-08 fills them. |
| `engine/pyproject.toml`, `uv.lock` | WT-00 pre-adds every known dependency. If you must add one, note it in the PR. On a rebase conflict, take `main`'s version, then run `uv add <dep>`, which re-locks. |
| `web/package.json`, lockfile | Only one web worktree at a time. |
| `CLAUDE.md` commands table | WT-00 lists every planned command marked *(planned)*. A worktree changes only its own rows to live. |
| `config/metrics.yaml` | Edited one worktree at a time (06, then 10). Never in parallel. |
| Generated files | On conflict, take either side, then run `make contracts` or `make docs`. |

## 8.5 Environment per worktree

| Thing | Rule |
|---|---|
| `.env` | Copied automatically by `.worktreeinclude`. Never commit it. |
| Python and Node deps | Run `make setup` once per new worktree. |
| Raw data | Shared: `GLINT_RAW_DIR=~/GlintData/raw`. Only WT-01, WT-02, WT-07 (and later pipeline runs) write there, under `raw.lock`. |
| Builds | Per worktree: `./data`. Build from shared raw with `glint refresh --no-download` (after WT-07), or with `glint fixtures synthetic` before that. |
| Ports | API `80NN`, web `30NN`, where NN is the worktree number. Example: `GLINT_API_PORT=8008 make dev-api` and `PORT=3005 make dev-web`. The main checkout uses 8000/3000. |
| DuckDB locks | One writer per file. Never point two worktrees at the same `GLINT_DB_DIR`. |

## 8.6 Contract change protocol

You'll need this when a worktree discovers that a contract (DSL, API model, enum, DB DDL, stage interface) has to change.

1. **Stop** the worktree session's work. Write down the change and why, in its decisions file.
2. In the main checkout, start a tiny worktree: `claude --worktree contract-<short-desc>`.
3. Make *only* the contract change:
   - Bump `DB_SCHEMA_VERSION` or `dsl_version` if a shape changed.
   - Run `make contracts`.
   - Update the WT-00 stubs and tests that break.
   - Add a line to `docs/decisions/CONTRACTS.md`.
4. Open a PR titled `CONTRACT: <desc>`. Wait for CI, then merge.
5. **Every** active worktree runs `git fetch origin && git rebase origin/main && make contracts && make check`.
6. Resume.

If you're changing contracts more than about once a week, the contracts were under-designed. Spend an hour on them instead of patching.

## 8.7 Lifecycle checklist (copy into every PR)

**Start**

```bash
cd ~/Claude/Glint
git switch main && git pull --ff-only
git fetch origin
claude --worktree wt03-normalize        # or: desktop app → new session → worktree option
```

- [ ] First message: paste the brief's prompt.
- [ ] Claude restates the goal, the owned paths and the acceptance criteria, and you confirm.
- [ ] Run `make setup` (Claude can run it). `.env` is present.
- [ ] In this branch, set your `docs/STATUS.md` row to 🟨 with the start date. It merges with the PR, so `main` is never edited directly.

**Build**

- [ ] Work in the brief's step order, committing `WT-03: <step>` after each one.
- [ ] Run `make check` before every commit.
- [ ] Rebase daily: `git fetch origin && git rebase origin/main`.
- [ ] If a contract change is needed, follow §8.6.

**Verify**

- [ ] Every acceptance box is ticked **with evidence**: a command plus its output, a test name, or a screenshot.
- [ ] The demo commands run, with output pasted into the PR.
- [ ] You hand-check 2–3 numbers against the filing (when the PR produces numbers).
- [ ] A review subagent runs (§8.8), and its findings are fixed in a separate `WT-03: review fixes` commit.
- [ ] `docs/decisions/WT-03.md` is updated.

**Merge**

```bash
git fetch origin && git rebase origin/main && make check
git push -u origin worktree-wt03-normalize
gh pr create --title "WT-03 normalize: FY/Q/TTM financials from XBRL" --body-file .pr.md
```

- [ ] Set your `docs/STATUS.md` row to ✅ in the PR (merged date, sessions used).
- [ ] CI is green, then **squash-merge** on GitHub.
- [ ] Other active worktrees rebase onto `origin/main`.

**Clean up**

- [ ] Exit the session (`/exit`) and choose *remove*. Or run `git worktree remove .claude/worktrees/wt03-normalize`.
- [ ] Turn on GitHub's "Automatically delete head branches" once, so remote branches tidy themselves.

## 8.8 Review protocol

Before opening the PR, say to Claude in the worktree session:

> Spawn a fresh review subagent. It only reads, so it doesn't need its own worktree; it must see this branch. Give it `docs/worktrees/WT-03-normalize.md`, `docs/SPEC.md` Part 1.5 (principles), and the output of `git diff origin/main...HEAD`. Ask it to report, most severe first: (1) acceptance criteria not met, (2) principle violations (fabricated values, missing null reasons, provider ratios, network in tests), (3) bugs, each with a concrete failure scenario, (4) missing tests. No style nits. Then fix the real findings in one commit.

You review three things yourself: the demo output, the hand-checked numbers, and the decisions file. You don't need to read every line, but you do need to read every *number*.

## 8.9 `docs/STATUS.md` template

```markdown
| WT | Name | Wave | Status | PR | Started | Merged | Sessions | Notes |
|----|------|------|--------|----|---------|--------|----------|-------|
| 00 | foundation | 0 | ⬜ | | | | | |
| 01 | sec-ingest | 1 | ⬜ | | | | | |
…
Status: ⬜ not started · 🟨 building · 🟦 in review · ✅ merged · ⛔ blocked (say on what)
```

## 8.10 The standard prompt

Every brief's prompt starts with "Follow the standard prompt". This is what it means:

```
You're in the Glint repo, worktree WT-NN (<name>).
1. Read CLAUDE.md, docs/worktrees/README.md (the rules), and your brief docs/worktrees/WT-NN-<name>.md.
2. In ≤6 lines restate: goal, paths you own, what you must not touch, acceptance criteria. Wait for my OK.
3. Edit only the paths under "Owns". If you need a contract change or another worktree's path, stop and tell me what and why.
4. Follow the brief's steps in order. Commit after each: "WT-NN: <step>". Run `make check` before every commit.
5. Record non-obvious choices in docs/decisions/WT-NN.md (one dated line: choice + why).
6. Never invent numbers, never call the network in tests, never use vendor-computed ratios.
7. When done: run the demo commands and paste output; tick every acceptance box with evidence; run the review protocol (§8.8); fix findings in a separate commit; draft the PR body as .pr.md.
```

---

# Part 9: Worktree briefs

Every brief has the same shape:

- **Header table:** wave, size, what must be merged first, worktree name, branch, ports.
- **Goal**
- **Owns:** the only paths it edits.
- **Reads / must not touch**
- **Steps**
- **Acceptance criteria:** tick each with evidence.
- **Tests**
- **Demo commands**
- **Decisions to record**
- **Gotchas**
- **Paste-in prompt**

In WT-00 each brief becomes `docs/worktrees/WT-NN-<name>.md`.

---

## WT-00 · foundation ★

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 0 | L | — | `wt00-foundation` | `worktree-wt00-foundation` | 8000 / 3000 |

**Goal.** Build the skeleton that makes every later worktree independent: repo, tooling, CI, docs, the SEC gateway, **all contracts**, pre-wired CLI and API stubs, real fixtures and synthetic data. After this merges, five worktrees can start at once without touching shared files.

**Step 0 (you, in Terminal, before Claude):**

```bash
mkdir -p ~/Claude/Glint && cd ~/Claude/Glint
git init -b main
mv ~/Downloads/stock-screener-plan.md .        # this file
git add . && git commit -m "Plan"
gh repo create glint --private --source=. --push
claude                                          # accept the workspace-trust prompt once, then /exit
git fetch origin
claude --worktree wt00-foundation
```

**Owns.** Everything except the module bodies that later worktrees fill in. In practice: the repo root files, `.github/`, `config/` (initial versions), `contracts/`, `engine/glint/{core,contracts,fixtures}/`, `engine/glint/cli.py`, `engine/glint/api/app.py` plus router stubs, stub `__init__.py` modules for every package, `engine/tests/fixtures/`, the `web/` scaffold and `docs/`.

**Steps**

1. **Repo hygiene.**
   - `.gitignore`: `data/`, `.env*` (but not `.env.example`), `.venv/`, `node_modules/`, `web/.next/`, `.claude/worktrees/`, `*.duckdb`, `.pr.md`.
   - `.worktreeinclude`: `.env` and `web/.env.local`.
   - `.env.example`: exactly as in §5.6.
2. **Docs.**
   - Split this plan into files:
     - Parts 1–7 → `docs/SPEC.md`
     - Part 8 → `docs/worktrees/README.md`
     - Each Part 9 brief → `docs/worktrees/WT-NN-<name>.md`
     - Appendix A → `CLAUDE.md`
   - Create `docs/DESIGN.md` from §3.4, marked *proposal*.
   - Create `docs/STATUS.md` (§8.9) with every row ⬜.
   - Create `docs/decisions/README.md` and `docs/decisions/CONTRACTS.md`.
   - Write `README.md` with a quickstart (setup, check, dev).
   - Delete the root `stock-screener-plan.md` in the same commit, so the split files are the single source of truth.
3. **Engine scaffold** (`engine/`):
   - Create the `uv` project (Python ≥ 3.12, package `glint`).
   - Add every dependency from §5.1 now (duckdb, polars, pydantic, pydantic-settings, httpx, tenacity, aiolimiter, orjson, typer, rich, fastapi, uvicorn, rapidfuzz, pyyaml, yfinance). Dev deps: pytest, pyright, ruff.
   - Configure ruff (line length 100, sensible rules) and pyright strict.
   - Configure pytest markers: `live`, `slow`.
4. **Core** (`glint/core/`):
   - `settings.py`: pydantic-settings, reading `.env`, with `~` expanded.
   - `paths.py`: raw, db, builds, current pointer, user db.
   - `errors.py`: `GlintError`, `SourceError`, `NotCoveredError`, `ContractError`.
   - `log.py`: structured logging.
   - `filelock.py`: an exclusive lock on `GLINT_RAW_DIR/raw.lock`.
   - `http.py`: the SEC gateway. It sets the User-Agent from settings, limits rate with `aiolimiter` (`GLINT_SEC_MAX_RPS`), retries with tenacity on 429/5xx/network errors (exponential backoff with jitter), supports conditional GET (ETag and Last-Modified stored next to the file), and streams large downloads to disk. **Nothing else may call SEC.**
   - `cache.py`: a JSON file cache with TTLs and schema-versioned keys (`sec:companyfacts:v1:<cik>`), used by fixtures and dev lookups.
5. **Contracts** (`glint/contracts/`), exactly as specified in Parts 2, 4 and 5:
   - `enums.py`: `LineItem` (every item in Appendix B), `Sector` (Appendix C list), `Kind`, `NoteCode` (§2.4), `Unit`, `Basis`, `Tier`, `Category`.
   - `metrics.py`: a `MetricDefinition` model (id, name, category, unit, better, tier, priority, basis, definition, inputs, applicability, status `planned|live`).
   - `screen.py`: the Screen DSL with every validation rule in §5.4. Validation that needs the registry takes the registry as an argument.
   - `api.py`: request and response models for every endpoint in §5.5, including v1/v2 models (marked so).
   - `db.py`: DDL for every table in §4.7, plus `DB_SCHEMA_VERSION = 1`.
   - `pipeline.py`: `BuildContext`, `Stage` (protocol: `name`, `deps`, `run(ctx) -> StageResult`), and `StageResult` (counts, warnings, duration).
6. **Registries** (`config/`):
   - `metrics.yaml`: **every** metric in §2.4 with full metadata, `status: planned`.
   - `concepts.yaml`: Appendix B.
   - `sectors.yaml`: Appendix C.
   - `thresholds.yaml`: flag thresholds (§2.10), audit rules (§4.6), freshness limits, tolerance `1e-9`.
   - Empty `sector_overrides.yaml` and `share_classes.yaml`, each with a comment header.
   - `presets/README.md`.
   - A test checks that `metrics.yaml` parses into `MetricDefinition` and that every id is unique and snake_case.
7. **CLI skeleton.** In `glint/cli.py`, register every sub-app: `fixtures`, `ingest`, `universe`, `price`, `financials`, `metrics`, `screen`, `refresh`, `serve`, `audit`, `smoke`. Each lives in its own module and prints `not implemented yet (WT-NN)` with exit code 2.
8. **API skeleton.**
   - `glint/api/app.py` is a factory that registers routers for every §5.5 path, returning 501 with `{error:"NOT_IMPLEMENTED"}`.
   - `/api/health` and `/api/meta` really work: `meta` reads `data/current.json` if it exists.
   - Add `scripts/export_openapi.py`, which writes `contracts/openapi.json` and `contracts/screen.schema.json`.
9. **Web scaffold** (`web/`):
   - Next.js App Router with TypeScript strict and `noUncheckedIndexedAccess`.
   - Tailwind with CSS-variable tokens from §3.4, ESLint flat config, Vitest and Playwright.
   - `openapi-typescript` generates `src/lib/api/types.ts`.
   - One placeholder page showing `/api/meta`.
10. **Fixtures (real).** Implement `glint fixtures sec`:
    - For each ticker in Appendix D, fetch companyfacts and submissions through the gateway.
    - Trim to the tags in `concepts.yaml` plus dei cover tags.
    - Write `engine/tests/fixtures/sec/<TICKER>.companyfacts.json` and `<TICKER>.submissions.json`.
    - Also save a trimmed `company_tickers_exchange.json`.
    - Choose the SPAC, recent-IPO and FY-change examples at runtime from submissions, and record which you picked in `docs/decisions/WT-00.md`.
    - Keep the total fixture size under 25 MB.
11. **Fixtures (synthetic).** Implement `glint fixtures synthetic --n 6000 --seed 7`:
    - Build `data/builds/synthetic.duckdb` with `companies` and `metrics_snapshot` (+ `metric_notes`, `metric_history`, `flags`) matching `db.py`.
    - Tickers are `SYN0001…`, names are "Synthetic Co 0001", sectors are spread realistically, and values are plausible (sector-shaped distributions) with about 10% nulls carrying valid reason codes.
    - Write `data/current.json` pointing at it.
    - Export `web/mocks/{meta,metrics,companies}.json`.
    - **Synthetic data must be impossible to mistake for real data.** Every row has `kind="synthetic"`, and `meta.synthetic=true`.
12. **Make targets.**

    | Target | Does |
    |---|---|
    | `setup` | uv sync + npm ci |
    | `check` | lint, typecheck and tests for both |
    | `test` | Tests only |
    | `contracts` | Export OpenAPI and schema, then regenerate TS types |
    | `docs` | Generate `docs/metrics.md` from the registry |
    | `dev-api` | Runs on `${GLINT_API_PORT:-8000}` |
    | `dev-web` | Runs on `${PORT:-3000}` |
    | `fixtures` | Rebuild fixtures |
    | `synthetic` | Rebuild synthetic data |

13. **CI.** `.github/workflows/ci.yml` with the three jobs from §5.9.
14. **Docs check.** Make sure `CLAUDE.md`'s commands table lists every command, with *(planned)* where it isn't built yet.

**Acceptance criteria**

- [ ] `make setup && make check` passes locally. CI is green on the PR.
- [ ] `uv run glint --help` lists all 11 sub-apps. Each stub exits with code 2 and names its worktree.
- [ ] `make contracts` produces no diff after a clean checkout.
- [ ] `config/metrics.yaml` loads; every §2.4 metric is present with `status: planned`.
- [ ] Real fixtures exist for every Appendix D ticker, under 25 MB in total, and the picks are recorded in the decisions file.
- [ ] `glint fixtures synthetic` builds a 6,000-row DB, and `/api/meta` reports `synthetic: true`.
- [ ] `/api/health` returns 200. Every other route returns 501 with the error model.
- [ ] `.worktreeinclude` works: `claude --worktree test-include` contains `.env`. Remove that worktree afterwards.
- [ ] `docs/worktrees/` has 16 briefs plus `README.md`. `docs/STATUS.md` exists.
- [ ] No network calls in tests. Running `pytest` with Wi-Fi off passes.

**Demo commands:** `uv run glint --help` · `uv run glint fixtures synthetic` · `make dev-api` then `curl localhost:8000/api/meta`.

**Decisions to record:** fixture picks; the Python version; ruff rule set; any contract field you added that the plan didn't specify (with the reason).

**Gotchas**

- The SEC wants a real contact in the User-Agent. Use your own email in `.env`, never in committed files.
- Don't implement real logic in stubs. Later worktrees own it.
- Keep the generated files out of hand edits from day one.

**Paste-in prompt**

```
You're in the Glint repo, worktree WT-00 (foundation). The full plan is stock-screener-plan.md at the repo root.
Read Part 1.5 (principles), Part 5 (architecture), Part 8 (playbook), and the WT-00 brief in Part 9.
In ≤6 lines restate: goal, what you'll create, acceptance criteria. Wait for my OK.
Then do the 14 steps in order, committing "WT-00: <step>" after each and running `make check` before each commit (from step 3 on).
Contracts must match the plan exactly; if the plan is ambiguous, pick the simplest option and log it in docs/decisions/WT-00.md.
Never invent financial numbers; synthetic data must be unmistakably synthetic.
When done: paste demo output, tick each acceptance box with evidence, run a fresh review subagent on `git diff origin/main...HEAD` against this brief, fix findings in a separate commit, and draft .pr.md.
```

---

## WT-01 · sec-ingest

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 1 | M | WT-00 | `wt01-sec-ingest` | `worktree-wt01-sec-ingest` | — |

**Goal.** Download the SEC bulk files reliably. Turn them into `facts_raw` (Parquet, whitelisted tags only) and a `companies` table with tickers, exchanges, sectors, kinds and filing dates.

**Owns.** `engine/glint/ingest/sec/`, `engine/glint/universe/`, `config/sectors.yaml`, `config/sector_overrides.yaml`, `config/share_classes.yaml`, `engine/tests/ingest_sec/`, `engine/tests/universe/`, `docs/decisions/WT-01.md`.

**Reads.** `core/http.py`, `core/filelock.py`, `contracts/*`, `config/concepts.yaml`. **Must not touch:** contracts, `cli.py`, other worktrees' folders.

**Steps**

1. **Downloader** (`glint ingest sec`):
   - Fetch `companyfacts.zip`, `submissions.zip` and `company_tickers_exchange.json` into `GLINT_RAW_DIR/sec/<YYYY-MM-DD>/`, under `raw.lock`.
   - Use conditional GET, so an unchanged file is skipped.
   - Verify zip integrity, and write `manifest.json` (URL, bytes, sha256, last-modified, fetched_at).
   - Keep the last 3 dated folders.
2. **Facts extractor:**
   - Stream each member of `companyfacts.zip` *without extracting to disk*, and parse with orjson.
   - Keep taxonomies `us-gaap`, `ifrs-full` and `dei`, and only tags in `concepts.yaml` plus the dei cover tags.
   - Emit rows in the `facts_raw` schema to Parquet in batches, partitioned by `cik % 64`.
   - Log stats: companies parsed, facts kept, files with no kept facts.
3. **Companies from submissions:**
   - Fields: name, tickers, exchanges, sic, sicDescription, stateOfIncorporation, fiscalYearEnd, category, entityType, and former names.
   - From recent filings: latest 10-K/10-Q/20-F/40-F dates and accession numbers, any `NT 10-K`/`NT 10-Q` in the last 12 months, and fiscal-year-end changes.
4. **Ticker map:**
   - Canonical symbol format uses a dot for classes (`BRK.B`). Keep `sec_symbol` as given.
   - One CIK can have several tickers; store `tickers[]`.
   - Set a provisional `primary_ticker` (the first in the SEC file). WT-06 finalizes it by liquidity.
   - Exclude OTC by default with `exchange` kept, so the universe toggle can include it.
5. **Classification:**
   - `sector` comes from SIC via `sectors.yaml`, with `sector_overrides.yaml` applied.
   - `kind`:
     - `spac` for SIC 6770
     - `fund` for SIC 6722/6726
     - `shell` for an entity type or category that signals one (record your rule)
     - `operating` otherwise
   - `is_foreign_filer` if the latest annual report is a 20-F or 40-F.
   - `taxonomy` is whichever of us-gaap or ifrs-full holds the revenue facts.
   - `reporting_currency` is the most common currency unit on revenue facts.
6. **Investigate multi-class companies.** For GOOGL/GOOG and BRK.A/BRK.B, inspect what dei and us-gaap share facts companyfacts actually contains (per class, or total only?). Write the findings in the decisions file, and seed `share_classes.yaml` if needed (§4.3 rule 11).
7. **Universe summary** (`glint universe --summary`): counts by exchange, sector, kind and foreign/domestic, plus the number of CIKs with no XBRL facts. `glint universe AAPL` shows one company's record.
8. **Tests.**
   - Unit tests for symbol normalization, SIC → sector, kind rules and filing-date extraction (fixtures).
   - An extractor test on a tiny synthetic zip built in the test.
   - One `@pytest.mark.live` test for the downloader.

**Acceptance criteria**

- [ ] `glint ingest sec` completes. A second run the same day is a no-op (logged as unchanged).
- [ ] `facts_raw` has rows for every Appendix D company. Spot check: AAPL has revenue facts under at least one Appendix B revenue tag.
- [ ] `glint universe --summary` prints real counts, and the counts are recorded in `docs/decisions/WT-01.md`.
- [ ] GOOG and GOOGL map to one CIK, and BRK.A and BRK.B map to one CIK.
- [ ] Each Appendix D ticker gets its expected sector (table-driven test).
- [ ] Extraction peak memory is < 2 GB (`/usr/bin/time -l` on macOS), and the wall time is recorded.
- [ ] The multi-class investigation (step 6) is written up.
- [ ] No network in non-live tests.

**Demo commands:** `glint ingest sec` · `glint universe --summary` · `glint universe BRK.B` · `glint universe TSM`.

**Decisions to record:** real file sizes and times; universe counts; the shell-detection rule; multi-class findings; any SIC mapping changes.

**Gotchas**

- `fy`/`fp` in facts describe the filing. Leave them raw; WT-03 handles periods.
- `company_tickers_exchange.json` includes OTC and some non-operating entities.
- Some CIKs have tickers but no XBRL facts (funds, very new registrants). Keep them in `companies` with `has_facts=false`.
- Don't call per-company APIs for the universe: bulk only. The 10 req/s ceiling applies to everything.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-01 (sec-ingest).
Your brief: docs/worktrees/WT-01-sec-ingest.md. Spec context: docs/SPEC.md §2.3, §4.1–4.4, §4.7.
Bulk files only — never per-company SEC calls for the universe. Stream the zip; don't extract it to disk.
Step 6 (multi-class investigation) is research: write findings to docs/decisions/WT-01.md before coding share-class logic.
```

---

## WT-02 · prices

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 1 | M | WT-00 | `wt02-prices` | `worktree-wt02-prices` | — |

**Goal.** Daily prices for the whole universe through a swappable provider interface, plus the price-derived stats every price-tier metric needs.

**Owns.** `engine/glint/ingest/prices/`, `engine/tests/prices/`, `docs/decisions/WT-02.md`.

**Must not touch.** Contracts, `cli.py`, other modules.

**Steps**

1. **`PriceProvider` protocol:**
   - `bars_for_date(date) -> list[Bar]` (all tickers)
   - `history(ticker, start, end) -> list[Bar]`
   - `splits(since) -> list[Split]`
   - Errors raise `SourceError`. Every call is cached.
2. **`MassiveProvider`:**
   - Uses the grouped-daily endpoint with split-adjusted bars, and the API key from `.env`.
   - Paces itself with `MASSIVE_CALLS_PER_MIN` (default 5).
   - Treats an empty response on a weekday as a market holiday and records it, so it isn't refetched.
   - Never requests the current day (403 on the free plan).
   - Put the base URL in settings and confirm it against Massive's docs (Polygon.io was renamed Massive on 30 Oct 2025).
3. **`YFinanceProvider` fallback.** Batched history downloads (around 200 tickers per batch, with polite sleeps). It's used when there's no Massive key, and it logs that it's in fallback mode.
4. **Storage:** `GLINT_RAW_DIR/prices/daily/date=YYYY-MM-DD/part.parquet` under `raw.lock`, plus splits in `prices/splits.parquet`.
5. **Backfill** (`glint ingest prices --backfill 300`): resumable, skipping dates already on disk. It shows an ETA (about 51 minutes per 252 sessions at 5 calls a minute) and can be safely killed and restarted.
6. **Symbol mapping:** provider symbol ↔ Glint canonical (`BRK.B`). Write an unmatched report covering universe tickers with no prices and price tickers not in the universe (top 50).
7. **`price_stats`** (pure functions over polars): close, returns 1/3/6/12m, 12–1 momentum, 52-week high and % off it, 1-year volatility, 3-month average dollar volume and `history_days`. If there's too little history for a stat, it's null with `INSUFFICIENT_HISTORY`.
8. **Split check helper:** `split_between(ticker, d1, d2) -> ratio | None`, which WT-06 uses for share-count safety.
9. **CLI:** `glint ingest prices [--date D] [--backfill N]` and `glint price AAPL` (last bars plus stats).
10. **Tests:**
    - Recorded JSON fixtures for 3 grouped-daily dates and one split.
    - Unit tests for every stat (hand-computed tiny series), pacing logic (fake clock) and resume.

**Acceptance criteria**

- [ ] The backfill resumes after being killed, without refetching saved dates (shown in the logs).
- [ ] ≥ 95% of NYSE/Nasdaq universe tickers have a price on the latest date. The real % and the unmatched list are recorded.
- [ ] With `MASSIVE_API_KEY` empty, the fallback works for the Appendix D tickers and says so.
- [ ] Stats are correct on the hand-computed fixtures (exact to 1e-9).
- [ ] You eyeball `glint price AAPL`'s 52-week high against any public chart and note the date checked.
- [ ] No network in tests.

**Demo commands:** `glint ingest prices --backfill 30` · `glint price AAPL` · `glint price BRK.B`.

**Decisions to record:** the provider base URL and plan limits as you found them; the real backfill time; how the canonical symbol rules are implemented; holiday handling.

**Gotchas**

- Returns are **price-only** (no dividends). Label them that way.
- Adjusted bars feed returns, but market cap uses the *unadjusted* close × shares, with a split check.
- yfinance is unofficial: keep it behind the interface and never let it block a build.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-02 (prices).
Your brief: docs/worktrees/WT-02-prices.md. Spec context: docs/SPEC.md §4.1, §2.4 (price-tier metrics), §5.7.
All provider access goes through the PriceProvider interface. Free Massive plan = 5 calls/min, end-of-day, never today.
Before coding the Massive client, read Massive's current docs for the grouped-daily endpoint and record the exact URL/params in docs/decisions/WT-02.md.
```

---

## WT-03 · normalize ★

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 1 | L | WT-00 (step 9 needs WT-01) | `wt03-normalize` | `worktree-wt03-normalize` | — |

**Goal.** Turn raw XBRL facts into trustworthy, comparable financial series for every company: FY, discrete quarters, TTM and instants per line item, each value carrying its source tag and filing. **This is the hardest and most important worktree.** Take it slowly.

**Owns.** `engine/glint/financials/`, `config/concepts.yaml`, `engine/tests/financials/`, `docs/decisions/WT-03.md`.

**Must not touch.** Contracts (use the §8.6 protocol if `LineItem` needs a new member), `cli.py`, ingest code.

**Steps**

1. **Concept map loader.** Load `concepts.yaml` into typed structures: line item → kind (duration/instant) → ordered tags per taxonomy → expected unit kind → sign note → derivation rule. Validate it against the `LineItem` enum.
2. **Period engine** (pure):
   - Classify each fact by duration length (§4.3 rule 2).
   - Key periods by `(start, end)`, never by `fy`/`fp`.
   - Write a unit test for the "10-K comparatives tagged with the filing's `fy`" case, using a real fixture.
3. **Dedupe and precedence:**
   - For each (line item, period): pick the highest-priority tag with a value.
   - Within a tag, keep the latest-`filed` value as `value`, and the earliest as `first_filed_value`/`first_filed_date`.
   - Record `source_tag` and `source_accn`.
4. **Discrete quarters** (§4.3 rule 5), including derived Q2/Q3/Q4 with `derived=true`.
5. **TTM** (§4.3 rule 6): contiguous quarters only, with the FY consistency check logged as a warning when it fails.
6. **Instants, averages and history:**
   - The MRQ instant per line item.
   - The instant nearest to one year earlier (±45 days) for averages.
   - FY series (last 10) and TTM series (last 12 quarter-ends).
7. **Derived items** (§4.3 rule 9): gross_profit, total_liabilities, total_debt (no double count), ebitda, fcf. Each is flagged.
8. **Units, currency and shares:**
   - Reject unit mismatches.
   - Set `reporting_currency` per company.
   - Apply the share-count priority (§4.3 rule 11) and record `shares_as_of`.
   - Detect fiscal-year changes (rule 14) so no TTM straddles one.
9. **Write and report** (after WT-01 merges, rebase first):
   - Write the `financials` table for the whole universe from `facts_raw`.
   - `glint financials --coverage` prints the % of universe companies with each line item, at latest TTM/MRQ, split into domestic non-financials, financials and foreign.
   - Iterate on `concepts.yaml` until core coverage is ≥ 90% for domestic non-financials, or until gains are below 1 pp per pass (R1 tripwire). Record the final numbers.
10. **CLI.** `glint financials AAPL [--basis fy|q|ttm|mrq] [--periods 8] [--sources]` prints a table with periods as columns. `--sources` shows the tag and accession per cell.

**Acceptance criteria**

- [ ] For every Appendix D company, core items for the latest FY are present, or there's a reason logged (for example JPM gross profit: n/a by design).
- [ ] For AAPL, MSFT, KO and NVDA, the TTM at the last fiscal year end equals the FY value within 0.5%, and the sum of 4 discrete quarters equals TTM exactly.
- [ ] NVDA (52/53-week year), MSFT (June FY) and AAPL (September FY) get correct period labels and ends.
- [ ] TSM is built from `ifrs-full` tags in its reporting currency, with currency recorded.
- [ ] The comparatives test proves `fy`/`fp` isn't used to identify periods.
- [ ] You check 2 values per company for AAPL, KO and NVDA against the 10-K (revenue, CFO). They're entered in `engine/tests/golden/golden_values.csv` with accession and location.
- [ ] Coverage report numbers are recorded (step 9).
- [ ] All period logic has unit tests, and coverage of `financials/` is ≥ 90% (`pytest --cov`).

**Demo commands:** `glint financials AAPL --basis ttm --periods 8 --sources` · `glint financials JPM --basis fy` · `glint financials TSM --basis fy` · `glint financials --coverage`.

**Decisions to record:** every tag added to or reordered in `concepts.yaml` (with the company that needed it); duration bounds you changed; the total_debt rule as implemented; coverage numbers per pass.

**Gotchas**

- The same number appears in many filings. Dedupe by period, not by accession.
- Q4 is never filed. YTD facts are how you get Q2, Q3 and Q4.
- Capex, dividends and buybacks are positive numbers representing outflows.
- `Liabilities` is often missing, so derive it. `LongTermDebt` often includes the current portion.
- Banks have no gross profit or current assets. That's a null with a reason, not a bug to fix.
- Don't "fix" weird values by hand in code. Use a config entry with a reason, or leave a null with a note.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-03 (normalize).
Your brief: docs/worktrees/WT-03-normalize.md. Spec context: docs/SPEC.md §4.3 (read every rule twice), §4.6, §4.7, Appendix B.
Work from committed fixtures in engine/tests/fixtures/sec/ for steps 1–8; step 9 waits until WT-01 is merged (rebase first).
Periods are identified by start/end dates only. Never sum alternative tags. Every derived value is flagged.
If a value looks wrong, show me the raw facts behind it before changing any rule.
```

---

## WT-04 · screen-engine

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 1 | M | WT-00 | `wt04-screen-engine` | `worktree-wt04-screen-engine` | — |

**Goal.** Compile any valid Screen JSON into fast, safe DuckDB SQL over `metrics_snapshot`. Return results, the sieve, near misses and rank scores with factor contributions. It's developed entirely against the synthetic build.

**Owns.** `engine/glint/screen/`, `engine/tests/screen/`, 3 starter presets in `config/presets/` (`magic-formula.json`, `quality-compounders.json`, `dilution-watch.json`), `docs/decisions/WT-04.md`.

**Must not touch.** Contracts (the DSL is fixed; use the protocol), the API, the web.

**Steps**

1. **Semantic validation** on top of pydantic: ids exist and are `live`; the comparator suits the unit; `between` order; weights; depth.
   - **Synthetic builds treat every registry id as live.** Make this a flag on the registry loader, not a hack.
2. **Universe stage.** SQL `WHERE` clauses from the `universe` block, with every value bound as a parameter. Column names come only from the registry allow-list.
3. **Relative stats.** Compute `percent_rank()` and the sector median with window functions **over the universe-filtered set**. If a sector has fewer than 5 companies, the result is null with `SMALL_PEER_GROUP`.
4. **Filter compiler.** Handles every comparator in §2.5, AND/OR nesting, `missing: fail|pass` and the float tolerance from `thresholds.yaml`.
5. **Sieve.** Sequential counts per top-level AND child, with `removed` and `removed_missing`. An OR group is one step. Mark the binding step.
6. **Near misses.** Companies that pass the universe and fail exactly one top-level filter, closest first (§2.7), up to 25, with the failed filter, value and threshold.
7. **Ranking.**
   - `percentile_composite`: direction-aware, weights re-normalized over present factors, `min_factor_coverage`.
   - `rank_sum`.
   - Contributions per factor.
   - Deterministic tie-break by ticker.
8. **Results.** Assemble the requested columns plus per-cell note codes, sort, limit and total.
9. **Presets.** A loader that validates `config/presets/*.json` at startup, plus the 3 starters (thresholds are provisional; WT-10 tunes them).
10. **CLI.** `glint screen <file.json|preset-id> [--synthetic] [--explain]` prints the sieve, the top results and the near misses. `--explain` prints the SQL with parameters.
11. **Performance check.** 10 filters with near misses on 6,000 synthetic rows: p95 < 100 ms in-process (pytest-benchmark or a timing loop).

**Acceptance criteria**

- [ ] Property tests over random valid screens (seeded): every result satisfies every filter, sieve counts never increase, and every near miss fails exactly one top-level filter.
- [ ] An injection test: a metric id like `roic; DROP TABLE` is rejected at validation, and no SQL string concatenation of user values exists (grep test).
- [ ] Percentiles are computed after universe filters, proven by a test where changing the universe changes the percentiles.
- [ ] `missing: pass` vs `fail` behaves correctly, and `removed_missing` is accurate.
- [ ] Rank output is deterministic across 3 runs.
- [ ] p95 < 100 ms is recorded.
- [ ] The 3 starter presets validate and run on synthetic data.

**Demo commands:** `glint screen magic-formula --synthetic` · `glint screen quality-compounders --synthetic --explain`.

**Decisions to record:** how pp and vs-median comparisons were implemented; the near-miss distance for percentile filters; the performance numbers.

**Gotchas**

- Percent values are fractions everywhere. A threshold of `15` for ROIC is a bug the validator should warn on: `|value| > 2` for a `frac` metric triggers a warning.
- `percent_rank()` on nulls: exclude them from the window, then join back.
- Don't compute any metrics here. Read the snapshot only.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-04 (screen-engine).
Your brief: docs/worktrees/WT-04-screen-engine.md. Spec context: docs/SPEC.md §2.5–2.8, §5.4.
Build and test only against the synthetic build (`glint fixtures synthetic`). All user values are bound parameters; identifiers come only from the registry allow-list.
```

---

## WT-05 · web-ui

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 1 | L | WT-00 | `wt05-web-ui` | `worktree-wt05-web-ui` | web 3005 |

**Goal.** The whole Glint interface, built against **mock mode**: shape-correct synthetic responses and an unmissable SYNTHETIC banner. It will switch to the real API in WT-09 with no component changes.

**Owns.** `web/` (except `src/lib/api/types.ts`), `docs/DESIGN.md`, `docs/decisions/WT-05.md`.

**Must not touch.** `engine/`, contracts and the generated types.

**Steps**

1. **Design pass with you first.**
   - Turn §3.4 into `docs/DESIGN.md` and Tailwind tokens.
   - Build one static "kitchen sink" page (`/dev/kitchen-sink`) with buttons, chips, a table, the sieve, a drawer, both themes and both densities.
   - **Get your sign-off on the look before building features.**
2. **Data layer.**
   - A typed client (`openapi-fetch` over the generated types) wrapped in TanStack Query hooks.
   - **Mock mode** (`NEXT_PUBLIC_GLINT_MOCK=1`): MSW handlers serve `web/mocks/*` and generate *shape-correct* screen responses. They return rows sampled from synthetic companies, sieve steps named after the request's filters with decreasing counts, and requested columns present.
   - Mock mode **never pretends to filter correctly**. It only exercises UI states. The banner is always visible.
3. **Units and formatting.** `units.ts` handles display↔fraction conversion and `format.ts` the per-unit formats (§3.3), with exhaustive unit tests. Nothing else formats numbers.
4. **Layout:** a top bar (universe chips, presets, export, share, as-of line), the filter panel, the main area (sieve, table, near misses) and a right drawer.
5. **Filter builder:**
   - A metric picker (search, category groups, definition and unit preview).
   - A comparator select limited to valid ones.
   - A unit-aware value input.
   - A distribution histogram under the input (from `/api/distribution`) with a threshold marker and pass count.
   - AND groups plus one level of OR group in the UI, and a `missing` toggle.
6. **Results table:**
   - TanStack Table + Virtual, with a column picker, sorting and a pinned ticker column.
   - "—" vs "n/m" with reason tooltips, a flag count and a coverage badge.
   - Clicking a row opens the drawer.
7. **Sieve bar:** stacked trays with counts and `−k missing`, the binding step highlighted, and clicking a step scrolls to its filter.
8. **Near misses** panel.
9. **Company drawer** (§2.9) and the `/company/[ticker]` page: metrics by category, Recharts sparklines, flags as questions, source links and why-passed.
10. **Pages:** `/presets`, `/metrics` (dictionary from the registry), `/about` (placeholder content; WT-10 fills it).
11. **URL state:** Screen JSON ↔ `?s=` (lz-string), debounced, with back/forward undo.
12. **States and accessibility:** loading, empty (suggest loosening the binding filter), API down, no build, and keyboard shortcuts (§3.3). Reduced motion and focus rings.
13. **Tests:** Vitest for units, format and the URL codec. Playwright (mock mode): load, add a filter, apply a preset, open the drawer, export CSV, reload the share URL.

**Acceptance criteria**

- [ ] You've signed off the kitchen-sink page, recorded in the decisions file with the date.
- [ ] Every number in the UI passes through `format.ts`. A lint rule or grep test enforces no `toFixed` or `toLocaleString` elsewhere.
- [ ] No raw colors in components; tokens only. Both themes and both densities work.
- [ ] Usable at 1280–1600 px. At 390 px there's no horizontal *page* scroll (the table scrolls inside its container).
- [ ] Everything is reachable by keyboard. Shortcuts work, and reduced motion disables animation.
- [ ] The SYNTHETIC banner shows on every page in mock mode, and you can't hide it.
- [ ] Playwright passes in CI (mock mode).

**Demo:** `PORT=3005 NEXT_PUBLIC_GLINT_MOCK=1 make dev-web`. Screenshots of the screener, drawer, metrics page, light theme and empty state go in the PR.

**Decisions to record:** the final palette and fonts; table library settings; anything in the DSL you found awkward in the UI. Don't change it; propose it via §8.6.

**Gotchas**

- Never compute or "fix" metrics in the browser. Display only.
- Unit conversion happens in exactly one place.
- Keep Recharts out of the table rows (performance). Sparklines belong in the drawer only.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-05 (web-ui).
Your brief: docs/worktrees/WT-05-web-ui.md. Spec context: docs/SPEC.md Part 3, §2.5–2.12, §5.5.
Step 1 is a design pass: build the kitchen-sink page and stop for my sign-off before any feature work.
Use mock mode only (PORT=3005). Mock responses are shape-correct but must never look like real filtering or real companies.
```

---

## WT-06 · metrics ★

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 2 | L | WT-01, WT-02, WT-03 | `wt06-metrics` | `worktree-wt06-metrics` | — |

**Goal.** Compute every P0 metric (and as many P1 as time allows) for every company, with a reason code for every null. Also flags, data quality and the snapshot archive. This is where the numbers you'll quote in pitches get made.

**Owns.** `engine/glint/metrics/`, `engine/glint/flags/`, `engine/glint/quality/`, `config/thresholds.yaml`, the `formula`/`status`/`applicability` fields of `config/metrics.yaml`, `engine/tests/metrics/`, `docs/decisions/WT-06.md`.

**Must not touch.** Financials logic (ask WT-03's owner, which is you on `main`, via a small PR), contracts, screen, API.

**Steps**

1. **Inputs frame.** One polars frame per build joining:
   - `companies`
   - Latest TTM, MRQ and averages
   - TTM 1 year ago (for growth and changes)
   - FY series (for CAGR and Piotroski)
   - `price_stats` for the **primary ticker**
   - Shares with `shares_as_of`

   Finalize `primary_ticker` as the class with the highest `avg_dollar_volume_3m`.
2. **Market cap and EV.**
   - Market cap = unadjusted close × shares. Check for a split between `shares_as_of` and the price date (WT-02 helper): adjust with the ratio noted, or null with a reason.
   - Apply the multi-class rules from `share_classes.yaml`.
   - Foreign filers get `FOREIGN_PRICE_BASIS` unless they're eligible (§4.3 rule 13).
3. **Metric functions.** One pure function per metric id, registered by id. Each returns `(values, note_codes)`. Implement **all P0 first**, category by category, with unit tests on tiny hand-built frames (including the negative-denominator, missing-input and n/m paths).
4. **Applicability.** Apply the §4.5 matrix from `metrics.yaml` after computing, and override with `NOT_APPLICABLE_SECTOR`.
5. **Composite scores.**
   - `piotroski_f`, with all 9 components stored in `metric_history` or as a JSON evidence column for drill-down.
   - `altman_z` and `greenblatt_roc`.
6. **History.** `metric_history` for the drawer sparklines and change metrics: revenue, operating_margin, fcf, share count, roic and gross_margin (FY last 10 + TTM last 12).
7. **Flags.** A rule engine reading `thresholds.yaml`. It renders the question text with evidence values (formatted with units) and stores them in `flags`.
8. **Quality.** `data_coverage`, `days_since_filing` and `flag_count`.
9. **Write and archive.**
   - Write `metrics_snapshot` (wide), `metric_notes`, `metric_history`, `flags` and quality into the build.
   - Archive the snapshot to `GLINT_RAW_DIR/snapshots/date=<as_of>/` as Parquet. **This starts your point-in-time history.**
10. **Registry sync.** Every `live` id has a function and vice versa, and `status` flips to `live` as each metric lands. A test enforces it.
11. **Audit** (`glint audit`): §4.6 rules plus a per-metric distribution (p1/p5/p50/p95/p99, null % by reason) for the whole universe. It prints the top outliers for each rule with the company and the inputs behind them.
12. **CLI.** `glint metrics AAPL [--category valuation] [--explain roic]`. `--explain` prints the formula, every input with its value, period, source tag and accession, and the result.

**Acceptance criteria**

- [ ] Every P0 metric is `live`. The P1s not done stay `planned`, and their list is recorded.
- [ ] **Every null has exactly one reason code.** A test scans the whole snapshot.
- [ ] Behaviour checks, as table-driven tests on fixtures:
  - JPM: EV metrics, gross margin, current ratio and Altman are `NOT_APPLICABLE_SECTOR`.
  - SBUX: `pb` and `debt_to_equity` are `NEGATIVE_DENOMINATOR`.
  - RIVN: `pe_ttm` is `NEGATIVE_DENOMINATOR` and `earnings_yield` < 0.
  - TSM: price metrics are `FOREIGN_PRICE_BASIS`, and margins are present.
- [ ] **Hand-check:** for 5 companies (AAPL, KO, NVDA, KHC, XOM), you recompute 6 metrics each from the 10-K in a spreadsheet: gross_margin, operating_margin, roic, fcf_margin, net_debt_to_ebitda, revenue_growth_yoy. All are within 0.5% and entered as golden rows.
- [ ] `glint audit` runs on the full universe. Every outlier class has been looked at, and is either fixed upstream or explained in the decisions file.
- [ ] Null rate per P0 metric for domestic non-financials is recorded. Core metrics are ≥ 90% non-null, or the gap is explained.
- [ ] The same raw inputs produce an identical snapshot (determinism test).

**Demo commands:** `glint metrics AAPL --explain roic` · `glint metrics JPM` · `glint audit --top 10`.

**Decisions to record:** the tax-rate rule as implemented; the invested-capital definition; primary-ticker selection; null rates; every audit finding and what you did about it.

**Gotchas**

- Don't mix bases: TTM flows with MRQ instants, and averages use the 1-year-ago instant.
- Tiny denominators create absurd ratios. **Don't clip for display**, but the audit has to surface them.
- Never fall back to a provider's market cap or ratio. Compute it or null it.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-06 (metrics).
Your brief: docs/worktrees/WT-06-metrics.md. Spec context: docs/SPEC.md §2.4 (every definition is binding), §2.10, §4.3 rules 11–13, §4.5, §4.6.
Build a real database from shared raw data first (I'll tell you if WT-07's `glint refresh --no-download` exists yet; otherwise call the stages directly).
For every metric: write the test with hand-computed numbers before the implementation. Show me `glint metrics <T> --explain <metric>` for anything that looks off before changing a rule.
```

---

## WT-07 · pipeline ★

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 2 | M | WT-01, WT-02, WT-03 (merge **after** WT-06) | `wt07-pipeline` | `worktree-wt07-pipeline` | — |

**Goal.** One command, `glint refresh`, that rebuilds everything safely: build-then-swap, incremental skips, a run report, and the previous build preserved on failure.

**Owns.** `engine/glint/pipeline/`, `scripts/launchd/`, `engine/tests/pipeline/`, `docs/decisions/WT-07.md`.

**Must not touch.** Stage internals (call each module's public `Stage`), contracts.

**Steps**

1. **Stage registry.** Wrap each module's entry point as a `Stage` from `contracts/pipeline.py`:
   - `download_sec` → `extract_facts` → `companies` → `financials` → `prices` → `price_stats` → `metrics` → `flags_quality` → `archive_snapshot` → `publish`

   Until WT-06 merges, `metrics` is a stub stage that fails clearly.
2. **Runner.** Resolves dependencies, times each stage, collects `StageResult`s and writes `pipeline_runs`. Options: `--only`, `--from`, `--no-download`, `--skip-prices`, `--dry-run`.
3. **Build-then-swap.**
   - Write to `data/builds/<build_id>.duckdb` (where `build_id` = UTC timestamp).
   - On success, atomically replace `data/current.json` (write a temp file, then `os.replace`).
   - Keep the last 2 builds.
   - **Never open `user.duckdb`.** A test asserts it.
4. **Incremental logic:**
   - Skip the SEC download and extract when the manifest shows unchanged sources and a previous extract exists.
   - Prices fetch only missing dates.
   - Financials and metrics always recompute (fast).
5. **Failure handling.** If any stage fails, abort, keep the current build live, print the failing stage with the error and log path, and exit non-zero.
6. **Run report.** A console and markdown summary in `data/reports/<build_id>.md`:
   - Durations per stage and counts
   - Universe size
   - Coverage per line item and null rate per P0 metric, **compared with the previous build**. Drops of more than 2 pp are warnings (§4.6).
7. **Schedule (optional).** `scripts/launchd/com.glint.refresh.plist.template` at 09:15 London, logging to `~/GlintData/logs/`. `make schedule-install` and `make schedule-remove` manage it. It's documented, but not installed automatically.
8. **Timing.** Measure a cold run (`--skip-prices` if the backfill is not done), a warm run, and `--no-download`. Record all three against the §4.8 targets.

**Acceptance criteria**

- [ ] A cold `glint refresh` completes on your Mac, and the times are recorded.
- [ ] A second run the same day skips the SEC stages (shown in the report).
- [ ] **Kill test:** kill the process mid-`metrics`. `current.json` still points to the previous build, and the API (if running) keeps serving it.
- [ ] A test proves `user.duckdb` is never opened in write mode.
- [ ] The run report is produced, with the previous-build comparison.
- [ ] `--no-download` rebuilds from shared raw in a fresh worktree (this is how other worktrees get real data).

**Demo commands:** `glint refresh --dry-run` · `glint refresh` · `glint refresh --no-download` · `cat data/reports/<latest>.md`.

**Decisions to record:** stage order changes; real timings; retention policy.

**Gotchas**

- DuckDB allows one writer per file. The API opens builds read-only, and swaps are pointer flips, never in-place writes.
- Timezones: store UTC, and display London or ET explicitly.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-07 (pipeline).
Your brief: docs/worktrees/WT-07-pipeline.md. Spec context: docs/SPEC.md §4.2, §4.6–4.8, §5.7.
Call each module only through its Stage. Until WT-06 is merged, the metrics stage is a stub — don't implement metrics here.
The kill test is mandatory: show me it working.
```

---

## WT-08 · api

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 2 | M | WT-04 | `wt08-api` | `worktree-wt08-api` | api 8008 |

**Goal.** A FastAPI service exposing every §5.5 endpoint over the current build (synthetic or real), meeting the performance budgets, with contracts and generated TypeScript types in sync.

**Owns.** `engine/glint/api/` (router bodies), `engine/tests/api/`, regenerated `contracts/openapi.json`, `docs/decisions/WT-08.md`.

**Must not touch.** Request and response *models* (contracts; use the protocol), the screen engine internals, the web.

**Steps**

1. **Build access.**
   - Open a read-only DuckDB connection to the build in `current.json`.
   - Check the pointer's mtime at most every 30 s and reconnect on change.
   - Refuse with 503 `SCHEMA_MISMATCH` if the `DB_SCHEMA_VERSION` differs, or `NO_BUILD` if there isn't one.
2. **Endpoints**, in this order: `meta`, `metrics`, `sectors`, `presets`, `screen` (calls WT-04's engine), `distribution`, `search`, `companies`, `history`, `export`.
3. **Search:** exact ticker → ticker prefix → name prefix → rapidfuzz on name, with 10 results max, so "appel" finds AAPL.
4. **Company endpoint:** snapshot, notes, flags, history, sources (accession → SEC URL), and why-passed when `?screen=` (compressed) is supplied.
5. **Export:** stream CSV with the §2.12 columns and filename.
6. **Errors:** the §5.5 error model, `build_id` on every response, and structured request logs (path, ms, build).
7. **CORS** for `localhost:3000–3099` only.
8. **`glint serve`.** Runs uvicorn on `GLINT_API_PORT` with reload in dev.
9. **Contracts.** Run `make contracts`. Response-validation tests check that every endpoint's output validates against OpenAPI, using FastAPI's TestClient on the synthetic build.
10. **Performance.** A timing test for `/api/screen` with 10 filters and near misses on the 6,000-row synthetic build: p95 < 300 ms end to end. `companies` p95 < 150 ms.

**Acceptance criteria**

- [ ] Every §5.5 MVP endpoint is implemented, and v1/v2 routes still return 501.
- [ ] Contract tests pass, and `make contracts` produces no diff.
- [ ] The performance budgets are met and the numbers recorded.
- [ ] "appel" → AAPL, "brk b" → BRK.B and "googl" → GOOGL all work (on synthetic data, use equivalent SYN cases; repeat on the real build in WT-09).
- [ ] With no build, you get 503 `NO_BUILD` and a helpful message. A schema mismatch gives 503 `SCHEMA_MISMATCH`.
- [ ] Swapping `current.json` while the server runs picks up the new build within 30 s, with no restart.

**Demo commands:** `GLINT_API_PORT=8008 glint serve` · `curl -s localhost:8008/api/meta | jq` · `jq '.screen' config/presets/magic-formula.json | curl -s -X POST localhost:8008/api/screen -H 'content-type: application/json' -d @- | jq '.funnel'`.

**Gotchas**

- Presets are stored with metadata around the screen. The `/api/screen` body is the `screen` object only. Be consistent, and document it.
- Don't cache screen results across builds. Key any cache by `build_id`.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-08 (api).
Your brief: docs/worktrees/WT-08-api.md. Spec context: docs/SPEC.md §5.5, §5.7, §5.10, §2.9, §2.12.
Develop against the synthetic build on port 8008. Models are contracts — if one is wrong, stop and tell me (contract protocol §8.6).
```

---

## WT-09 · integration ★

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 3 | M | WT-05, WT-06, WT-07, WT-08 | `wt09-integration` | `worktree-wt09-integration` | api 8009 / web 3009 |

**Goal.** Real data end to end: a real build → API → UI, with the smoke and e2e suites, a one-command dev experience, and a README that works from a fresh clone.

**Owns.** `engine/glint/smoke/`, `web/e2e/real/`, wiring fixes in `web/src/lib/api/`, `Makefile` (`dev` target), `README.md`, `docs/decisions/WT-09.md`.

**Must not touch.** Metric formulas, the financials logic or contracts. Log bugs found there as tiny separate PRs from `main`, or use the protocol.

**Steps**

1. **Real build.** Run `glint refresh` (or `--no-download` from shared raw). Then run `glint audit` and skim the results.
2. **Wire the UI to the real API.** Set `NEXT_PUBLIC_GLINT_MOCK=0`. Fix any shape or behaviour mismatches without changing components' contracts.
3. **`make dev`.** Starts the API and the web together (ports from env), with one Ctrl-C to stop both.
4. **`glint smoke`.**
   - Runs every preset and checks: no errors, a total within [1, 2000], and sieve counts that never increase.
   - Looks up every Appendix D company and checks: 200 response, expected kinds and n/m codes.
   - Checks search cases.
   - Exits non-zero on any failure.
5. **Real-build e2e** (Playwright, local only, not CI): run a preset → open the drawer → the source link points at sec.gov → export CSV → reload the share URL.
6. **Performance on real data.** Re-measure the §5.10 budgets against the real build and record them.
7. **README quickstart.** Clone → `.env` → `make setup` → `glint ingest sec` → `glint ingest prices --backfill 300` → `glint refresh` → `make dev`, with honest timings.
8. **Known issues.** Write `docs/known-limits.md` for anything deferred.

**Acceptance criteria**

- [ ] `glint smoke` passes.
- [ ] The real-build e2e passes locally, with a screenshot of the real screener (dated) in the PR.
- [ ] The §5.10 budgets are met on real data, or there's a decision recorded with a follow-up.
- [ ] Fresh-clone test: following the README in a new worktree gives a working app. Data download time is excluded, and every step is noted.
- [ ] The mock banner never appears in real mode, and the real as-of stamps show.

**Demo:** `make dev` with screenshots, plus `glint smoke` output.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-09 (integration).
Your brief: docs/worktrees/WT-09-integration.md. Spec context: docs/SPEC.md §1.7, §5.8, §5.10.
You may not change metric formulas, financials logic, or contracts here — list any bugs you find and I'll open separate PRs.
```

---

## WT-10 · presets-methodology

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 3 | S–M | WT-06 (WT-08 to check presets in the UI) | `wt10-presets-methodology` | `worktree-wt10-presets-methodology` | api 8010 / web 3010 |

**Goal.** Twelve presets that return workable lists on real data, plus the methodology and metric dictionary that make every number explainable.

**Owns.** `config/presets/*.json`, `docs/methodology.md`, `web/src/content/` (about and methodology copy), definition *wording* in `config/metrics.yaml`, the generated `docs/metrics.md`, `docs/decisions/WT-10.md`.

**Must not touch.** Formulas, thresholds in `thresholds.yaml` or engine code.

**Steps**

1. **Presets.** Write all 12 from §2.8 with `summary`, `how_to_read`, `source` and `screen`. Run each with `glint screen <id>`.
   - Tune *universe* bounds and thresholds only until each returns roughly 10–100 names (net-nets may be fewer, and say so).
   - Log every threshold change, with before and after counts.
2. **Source lines.** Cite the book or paper (author, title, year). Don't claim returns. Where Glint's version differs from the source (shareholder yield excluding debt paydown; Greenblatt ROC as defined in §2.4), say so in `how_to_read`.
3. **Methodology** (`docs/methodology.md` and the `/about` page):
   - Data sources and tiers
   - Universe rules
   - Period rules (TTM, MRQ, averages)
   - The applicability matrix
   - Null codes in plain English
   - SIC-based sectors (not GICS)
   - Foreign filer limits
   - Survivorship and look-ahead disclaimer
   - "Educational tool. Not investment advice."
4. **Metric dictionary.**
   - Review every live metric's `definition` text for plain English. Each needs one sentence on *what it tells you* and one on *where it misleads*.
   - Add a worked example per metric using a real ticker, generated by `glint metrics <T> --explain <id>` output, never typed by hand.
   - Run `make docs`.
5. **Consistency test.** Every preset metric exists, is live and is P0, and every preset passes validation.

**Acceptance criteria**

- [ ] 12 presets run on the real build, with counts recorded in the decisions file (before and after tuning).
- [ ] Every preset has a source and a how-to-read, with no returns language. A grep test bans "outperform", "beat the market" and "returns of".
- [ ] The methodology page is complete and linked from the footer.
- [ ] Every live metric has plain-English what/where-it-misleads text and a generated example.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-10 (presets-methodology).
Your brief: docs/worktrees/WT-10-presets-methodology.md. Spec context: docs/SPEC.md §1.5, §2.4, §2.8, §4.4, §4.5, §2.15.
Tune universe bounds and thresholds only — never formulas. Worked examples come from `glint metrics --explain` output, never typed numbers.
```

---

## WT-11 · verify-release ★

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 3 | M | WT-09, WT-10 | `wt11-verify-release` | `worktree-wt11-verify-release` | api 8011 / web 3011 |

**Goal.** Prove the numbers are right, close the MVP and tag `v0.1.0`. This is the worktree where you personally do the most work.

**Owns.** `engine/tests/golden/`, `docs/release-notes.md`, `docs/known-limits.md` (append), `docs/decisions/WT-11.md`. Small fix PRs go to their owning areas *as separate PRs*.

**Steps**

1. **Golden set (you).** Bring the total to **30 golden values**:
   - 10 companies (mix sectors, FY ends, one foreign) × 3 items, taken straight from the filings.
   - Columns: `ticker, item, basis, period_end, expected, unit, accn, where_in_filing, verified_by, verified_on`.
   - The tests compare at 0.5% tolerance.
2. **Metric spot-check (you + Claude).** 20 more metric values recomputed by hand in a spreadsheet from the golden inputs. Disagreements get investigated with `--explain` before anything changes.
3. **Universe review.** Read `glint audit` and the coverage report. Every remaining outlier class is explained in `known-limits.md`.
4. **Full review.** A fresh review subagent reviews the whole repo against `docs/SPEC.md` §1.5 and §1.7, most severe first. Fixes go to their owners as small PRs.
5. **§1.7 checklist.** Tick each item with evidence in `docs/release-notes.md`.
6. **Use it for real.** Run 3 screens for an actual Nexus idea session and write down what was missing or confusing. That's your v1 priority list.
7. **Tag** `v0.1.0`, and push the tag.

**Acceptance criteria**

- [ ] 30 golden values pass, and 20 spot-checks agree or are explained.
- [ ] Every §1.7 criterion is ticked with evidence.
- [ ] No open P0 bugs. `known-limits.md` is honest and current.
- [ ] Release notes include the real numbers: universe size, coverage, timings and budgets.
- [ ] The v1 priority list from real use is recorded.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-11 (verify-release).
Your brief: docs/worktrees/WT-11-verify-release.md. Spec context: docs/SPEC.md §1.5, §1.7, §5.8.
I will enter golden values from the filings myself — set up the CSV, the test, and a helper that prints the exact facts (tag, period, accession) for any ticker/item so I can find them in the filing quickly. Never fill in expected values yourself.
```

---

## Wave 4: v1 and v2 worktrees

> **Gate:** start Wave 4 only after `v0.1.0` is tagged **and** you've used it for 2 weeks. Re-prioritize these four briefs using WT-11's "what was missing" list. They're written to be independent, so do them in any order, no more than 2 at a time.
>
> Two v1 features have no brief yet because their design depends on what you learn in the MVP:
> - **F20** (foreign filers: FX conversion plus ADR ratios, owned by the financials and metrics areas)
> - **F21** (restatement flag)
>
> Write them after v0.1 using the WT-03/WT-06 brief format, as `wt16-foreign-filers` and `wt17-restatements`.

## WT-12 · saved-screens

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 4 | M | WT-11 | `wt12-saved-screens` | `worktree-wt12-saved-screens` | api 8012 / web 3012 |

**Goal.** Saved screens, run history, "new entrants and leavers since last run", and watchlists, all in `data/user.duckdb`, which pipeline rebuilds never touch.

**Owns.** `engine/glint/user/` (new), `engine/glint/api/routers/user.py` (new router), `web/src/app/saved/`, related components, tests, `docs/decisions/WT-12.md`.

**Contract change needed first.** The v1 models for screens and watchlists already exist from WT-00. If they need changes, use the §8.6 protocol before starting.

**Steps**

0. **Wiring (Wave 4 only, so no parallel conflict):** register a `user` sub-app in `cli.py` and the user router in `api/app.py`, one line each.
1. **`user.duckdb` schema** (§4.7 user tables) with its own `USER_SCHEMA_VERSION` and **forward-only migrations**. Never drop user data. Migration tests run on a copy.
2. **CRUD** for saved screens: save from the current URL state, rename, delete with confirmation, and duplicate.
3. **Run history.** On each new build (or on demand), run every saved screen and store the tickers and counts per `build_id`.
4. **Diff.** Entered and left since the previous run, each with *which filter changed state* and the before/after values.
5. **Watchlists.** Add from the table or drawer. The watchlist view shows flags and metric changes since each ticker was added.
6. **Import/export** of saved screens as JSON (for sharing with Nexus without hosting).
7. **UI:** the `/saved` page, a "Save" button in the top bar, a diff badge ("+4 / −2") on saved screens, and watchlist stars.

**Acceptance criteria**

- [ ] A full `glint refresh` leaves saved screens and watchlists untouched (test, plus a manual check).
- [ ] The diff names the filter responsible for each entry and exit.
- [ ] Migration tests pass, and you can export and import a saved screen round-trip.
- [ ] A backup command: `glint user backup` copies `user.duckdb` to `~/GlintData/backups/` with a date.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-12 (saved-screens).
Your brief: docs/worktrees/WT-12-saved-screens.md. Spec context: docs/SPEC.md §2.14, §4.7, §1.5 rule 9.
User data must survive every rebuild and every migration. Write the "refresh doesn't touch user.duckdb" test first.
```

---

## WT-13 · nl-screens

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 4 | M | WT-11 | `wt13-nl-screens` | `worktree-wt13-nl-screens` | api 8013 / web 3013 |

**Goal.** Type a screen in plain English and get a **draft** Screen JSON shown as editable chips. It runs only when you press Apply. Claude never supplies company numbers.

**Owns.** `engine/glint/nl/` (new), `engine/glint/api/routers/nl.py`, the NL input component in `web/`, `engine/tests/nl/`, `evals/nl/`, `docs/decisions/WT-13.md`.

**Steps**

1. **Prompt.** Use the `anthropic` SDK, with the model from `GLINT_LLM_MODEL`. The system prompt contains the live metric registry (ids, names, units, definitions), the comparators, the unit rule ("percent → fraction") and the universe options. It contains **no company data**.
2. **Output.** Claude returns Screen JSON via structured output or tool use, validated with the same validator as WT-04, with one retry carrying the validation errors, then a clear failure message.
3. **Explanation.** Show a short "how I read your request" note beside the chips, and flag any phrase it couldn't map (for example "great management → no metric for this").
4. **Eval set.** `evals/nl/cases.yaml` holds 40 prompts with the expected filters (metric, comparator and value range). `make eval-nl` runs them manually (not in CI; it costs API calls) and prints the pass rate. Target ≥ 90%.
5. **Feature flag.** The UI hides the input when there's no `ANTHROPIC_API_KEY`. Log latency and token use per request.

**Acceptance criteria**

- [ ] Eval pass rate is ≥ 90% (recorded), and all unit-conversion cases pass.
- [ ] Unknown concepts are reported, never silently dropped or invented.
- [ ] A test proves no company values are sent to the model (inspect the request payload).
- [ ] Nothing runs before you press Apply.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-13 (nl-screens).
Your brief: docs/worktrees/WT-13-nl-screens.md. Spec context: docs/SPEC.md §2.13, §5.4, §1.5 rules 1 and 3.
Before writing code, check the current Anthropic SDK docs for structured outputs / tool use and record the approach in docs/decisions/WT-13.md. The model only translates intent into the DSL; it never sees or produces company numbers.
```

---

## WT-14 · history-pit

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 4 | M | WT-11 | `wt14-history-pit` | `worktree-wt14-history-pit` | api 8014 / web 3014 |

**Goal.** Make history useful (metric charts, plus "what did this screen return on date X" from archived snapshots) and decide, with evidence, whether a credible backtest is possible.

**Owns.** `engine/glint/history/` (new), the history router, history UI components, `docs/research/point-in-time.md`, `docs/decisions/WT-14.md`.

**Steps**

1. **Metric history charts** in the drawer and company page, for FY and TTM, with period labels and source tooltips.
2. **Snapshot browser.** Pick an archived date and run any screen against *that* snapshot. The UI says plainly which build and date it's using.
3. **Research spike** (a document, not a feature): could Glint rebuild point-in-time fundamentals from the `filed` dates in companyfacts?
   - What it would take to include delisted companies: a CIK history, a ticker history, a price source covering delisted names.
   - Cost, effort and the biases that would remain.
   - Conclusion: build, defer, or never.
4. **No performance numbers anywhere in the UI** from this work unless the research doc concludes "build" and you approve a separate brief.

**Acceptance criteria**

- [ ] Running a screen on an archived date works and is clearly labelled.
- [ ] The research doc exists, with a recommendation and the evidence behind it.
- [ ] A grep test confirms no returns or performance language was added to the UI.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-14 (history-pit).
Your brief: docs/worktrees/WT-14-history-pit.md. Spec context: docs/SPEC.md §2.15, §4.3 rule 3, §1.5.
Step 3 is research: write docs/research/point-in-time.md and stop for my decision before building anything backtest-shaped.
```

---

## WT-15 · deploy-schedule

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 4 | M | WT-11 | `wt15-deploy-schedule` | `worktree-wt15-deploy-schedule` | — |

**Goal.** Decide how Glint runs day to day (local and scheduled, or hosted for Nexus), then implement that choice safely.

**Owns.** `deploy/` (new), `scripts/launchd/` (finalize), CI deploy workflow (new file), `docs/deploy.md`, `docs/decisions/WT-15.md`.

**Steps**

1. **Decision doc first.** Compare:
   - **(a)** local with launchd (free, private, only you)
   - **(b)** API and DuckDB on a small VM or app host with a persistent volume, plus the web on a static/edge host
   - **(c)** a read-only static export of the latest snapshot (cheapest way to share)

   Cover cost per month, upkeep, auth needs, and **data licensing**: can you show price-derived data to other Nexus members under your price provider's plan? Read the terms and quote them.
2. **Implement the chosen option.**
   - If hosted: auth (at least a shared password, or proper accounts for Nexus), HTTPS, the refresh job scheduled on the host, backups of `user.duckdb`, and log retention.
   - If local: install the launchd job, with log rotation and a failure notification (macOS notification).
3. **Runbook:** how to deploy, roll back, rotate keys and restore user data.

**Acceptance criteria**

- [ ] You approve the decision doc before implementation.
- [ ] Licensing is checked and quoted, and the choice complies.
- [ ] Scheduled refreshes run for 7 days without manual help (logs attached).
- [ ] A restore from backup is tested.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-15 (deploy-schedule).
Your brief: docs/worktrees/WT-15-deploy-schedule.md. Spec context: docs/SPEC.md §4.8, §4.9, §1.5 rule 9.
Step 1 is a decision doc — research current hosting prices and the price provider's display/redistribution terms, cite sources, and stop for my decision.
```

---

# Appendices

## Appendix A: starter `CLAUDE.md`

````markdown
# Glint

Fundamentals-first US stock screener. Python engine (uv, DuckDB, polars, FastAPI) + Next.js UI.
Full spec: docs/SPEC.md · Worktree rules: docs/worktrees/README.md · Status: docs/STATUS.md

## Principles (never break)
1. Numbers that matter come from SEC filings (tier 1). Prices are tier 2 and labelled. AI never supplies numbers.
2. Every metric states its formula, inputs, basis, unit (config/metrics.yaml).
3. Never fabricate: missing = null + reason code. "—" missing, "n/m" not meaningful.
4. Compute ratios ourselves; never use vendor-computed ratios or market caps.
5. Flags are questions, not verdicts. "Educational tool. Not investment advice."
6. Show what's excluded and why. Don't rank non-comparable companies together.
7. Thresholds live in config/, never in code.
8. Never touch data/user.duckdb from the pipeline.

## Commands
| Command | What it does | Status |
|---|---|---|
| make setup | uv sync + npm ci | live |
| make check | lint + typecheck + tests (engine + web) | live |
| make contracts | regenerate OpenAPI, JSON Schema, TS types | live |
| make docs | regenerate docs/metrics.md | live |
| make dev | API + web together | (planned WT-09) |
| glint fixtures sec / synthetic | real trimmed fixtures / synthetic build | live |
| glint ingest sec | download + extract SEC bulk files | (planned WT-01) |
| glint universe --summary / glint universe TICKER | universe counts / one company | (planned WT-01) |
| glint ingest prices [--backfill N] | daily bars | (planned WT-02) |
| glint price TICKER | bars + price stats | (planned WT-02) |
| glint financials TICKER [--basis] [--sources] / --coverage | normalized series | (planned WT-03) |
| glint screen PRESET-OR-FILE [--explain] | run a screen in the terminal | (planned WT-04) |
| glint metrics TICKER [--explain id] | metrics with inputs | (planned WT-06) |
| glint audit | distribution + outlier checks | (planned WT-06) |
| glint refresh [--no-download] [--only/--from] | full pipeline, build-then-swap | (planned WT-07) |
| glint serve | API | (planned WT-08) |
| glint smoke | presets + company lookups on a real build | (planned WT-09) |

## Conventions
- Percentages are fractions everywhere (0.15). pp stored as fractions. Multiples are x.
- One gateway per source: SEC → core/http.py; prices → PriceProvider. No other network calls.
- Pure core (periods, metrics, DSL, ranking) with unit tests; I/O at the edges.
- Tests: real trimmed fixtures + synthetic build; never network, never real data dirs.
- Generated files (contracts/*.json, web/src/lib/api/types.ts, docs/metrics.md) are never hand-edited.
- Each worktree edits only the paths it owns (docs/worktrees/README.md §8.4).
- Decisions: one dated line in docs/decisions/WT-NN.md for every non-obvious choice.

## Gotchas
- companyfacts fy/fp describe the filing, not the period — use start/end.
- Q4 is never filed: Q4 = FY − 9M YTD.
- Capex/dividends/buybacks are positive outflows in XBRL.
- `Liabilities` often untagged; `LongTermDebt` may include the current portion.
- DuckDB: one writer per file; API is read-only; builds swap via data/current.json.
- Free Massive plan: 5 calls/min, end-of-day, never "today".
- SEC: User-Agent with contact required; ≤ 8 req/s; bulk files for the universe.
````

## Appendix B: XBRL concept map (starter for `config/concepts.yaml`)

Tags are in priority order. The IFRS column is a starting point, so **WT-03 verifies it against TSM** and extends it from coverage reports.

| Line item | Kind | us-gaap (in priority order) | ifrs-full (verify) |
|---|---|---|---|
| revenue | duration | `Revenues`, `RevenueFromContractWithCustomerExcludingAssessedTax`, `RevenueFromContractWithCustomerIncludingAssessedTax`, `SalesRevenueNet`, `SalesRevenueGoodsNet`, `RevenuesNetOfInterestExpense` | `Revenue`, `RevenueFromContractsWithCustomers` |
| cost_of_revenue | duration | `CostOfRevenue`, `CostOfGoodsAndServicesSold`, `CostOfGoodsSold`, `CostOfServices` | `CostOfSales` |
| gross_profit | duration | `GrossProfit` → else derived | `GrossProfit` |
| operating_income | duration | `OperatingIncomeLoss` | `ProfitLossFromOperatingActivities` |
| pretax_income | duration | `IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest`, `IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments` | `ProfitLossBeforeTax` |
| income_tax | duration | `IncomeTaxExpenseBenefit` | `IncomeTaxExpenseContinuingOperations` |
| net_income | duration | `NetIncomeLoss`, `NetIncomeLossAvailableToCommonStockholdersBasic`, `ProfitLoss` (*includes minority interest: flag it*) | `ProfitLossAttributableToOwnersOfParent`, `ProfitLoss` (flag) |
| interest_expense | duration | `InterestExpense`, `InterestExpenseNonoperating`, `InterestExpenseDebt` | `FinanceCosts` |
| dna | duration | `DepreciationDepletionAndAmortization`, `DepreciationAndAmortization`, `DepreciationAmortizationAndAccretionNet` | `DepreciationAndAmortisationExpense` |
| sbc | duration | `ShareBasedCompensation`, `AllocatedShareBasedCompensationExpense` | `AdjustmentsForSharebasedPayments` |
| rnd | duration | `ResearchAndDevelopmentExpense` | `ResearchAndDevelopmentExpense` |
| sga | duration | `SellingGeneralAndAdministrativeExpense` | `SellingGeneralAndAdministrativeExpense` |
| eps_diluted | duration | `EarningsPerShareDiluted` | `DilutedEarningsLossPerShare` |
| diluted_shares | duration | `WeightedAverageNumberOfDilutedSharesOutstanding` | `AdjustedWeightedAverageShares` |
| cfo | duration | `NetCashProvidedByUsedInOperatingActivities`, `NetCashProvidedByUsedInOperatingActivitiesContinuingOperations` | `CashFlowsFromUsedInOperatingActivities` |
| capex | duration (+ outflow) | `PaymentsToAcquirePropertyPlantAndEquipment`, `PaymentsToAcquireProductiveAssets` | `PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities` |
| dividends_paid | duration (+ outflow) | `PaymentsOfDividends`, `PaymentsOfDividendsCommonStock` | `DividendsPaidClassifiedAsFinancingActivities` |
| buybacks | duration (+ outflow) | `PaymentsForRepurchaseOfCommonStock` | `PaymentsToAcquireOrRedeemEntitysShares` |
| stock_issued | duration | `ProceedsFromIssuanceOfCommonStock`, `ProceedsFromStockOptionsExercised` | `ProceedsFromIssuingShares` |
| dps_declared | duration | `CommonStockDividendsPerShareDeclared`, `CommonStockDividendsPerShareCashPaid` | (none reliable; null) |
| cash | instant | `CashAndCashEquivalentsAtCarryingValue`, `CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents` (*includes restricted: flag it*) | `CashAndCashEquivalents` |
| st_investments | instant | `ShortTermInvestments`, `MarketableSecuritiesCurrent`, `AvailableForSaleSecuritiesDebtSecuritiesCurrent` | `CurrentFinancialAssetsAtFairValueThroughProfitOrLoss` (verify) |
| receivables | instant | `AccountsReceivableNetCurrent` | `TradeAndOtherCurrentReceivables` |
| inventory | instant | `InventoryNet` | `Inventories` |
| current_assets | instant | `AssetsCurrent` | `CurrentAssets` |
| total_assets | instant | `Assets` | `Assets` |
| ppe_net | instant | `PropertyPlantAndEquipmentNet` | `PropertyPlantAndEquipment` |
| goodwill | instant | `Goodwill` | `Goodwill` |
| intangibles | instant | `IntangibleAssetsNetExcludingGoodwill` | `IntangibleAssetsOtherThanGoodwill` |
| accounts_payable | instant | `AccountsPayableCurrent` | `TradeAndOtherCurrentPayables` |
| current_liabilities | instant | `LiabilitiesCurrent` | `CurrentLiabilities` |
| total_liabilities | instant | `Liabilities` → else derived (§4.3 rule 9) | `Liabilities` |
| debt_current | instant | `LongTermDebtCurrent`, `DebtCurrent`, `ShortTermBorrowings`, `CommercialPaper` (*sum the distinct ones; WT-03 decides and documents*) | `ShorttermBorrowings`, `CurrentPortionOfLongtermBorrowings` (verify) |
| debt_noncurrent | instant | `LongTermDebtNoncurrent`; else `LongTermDebt` (which *includes* the current portion, so don't add debt_current) | `LongtermBorrowings` (verify) |
| preferred | instant | `PreferredStockValue` | — |
| minority_interest | instant | `MinorityInterest` | `NoncontrollingInterests` |
| equity | instant | `StockholdersEquity` | `EquityAttributableToOwnersOfParent` |
| equity_incl_nci | instant | `StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest` | `Equity` |
| liabilities_and_equity | instant | `LiabilitiesAndStockholdersEquity` | `EquityAndLiabilities` |
| retained_earnings | instant | `RetainedEarningsAccumulatedDeficit` | `RetainedEarnings` |
| shares_outstanding | instant | `dei:EntityCommonStockSharesOutstanding`, `CommonStockSharesOutstanding`, then diluted weighted (flag) | `dei:EntityCommonStockSharesOutstanding` |

## Appendix C: SIC → Glint sector (starter for `config/sectors.yaml`)

**Glint sectors:** Technology · Communication · Consumer Discretionary · Consumer Staples · Health Care · Industrials · Materials · Energy · Utilities · Real Estate · Banks · Insurance · Capital Markets · Unclassified.

These are starter ranges. WT-01 checks them against the SEC SIC code list, splits ranges where needed, and verifies them with the Appendix D tickers. **Where ranges overlap, the narrower range or specific code wins.**

| SIC | Sector | Notes |
|---|---|---|
| 0100–0999 | Consumer Staples | Agriculture |
| 1000–1099, 1400–1499 | Materials | Metal and nonmetal mining |
| 1200–1299, 1311, 1381–1389 | Energy | Coal, oil and gas, field services |
| 1500–1799 | Industrials | Construction |
| 2000–2199 | Consumer Staples | Food, beverages, tobacco |
| 2200–2399, 2500–2599 | Consumer Discretionary | Textiles, apparel, furniture |
| 2400–2499, 2600–2699 | Materials | Lumber, paper |
| 2700–2799 | Communication | Publishing |
| 2800–2829, 2850–2899 | Materials | Chemicals (excluding pharma, soaps) |
| 2833–2836 | Health Care | Pharma, biotech |
| 2840–2844 | Consumer Staples | Soaps, cosmetics |
| 2900–2999 | Energy | Petroleum refining |
| 3000–3299 | Materials | Rubber, plastics, glass, stone |
| 3300–3399 | Materials | Primary metals |
| 3400–3569, 3580–3599 | Industrials | Fabricated metal, machinery |
| 3570–3579 | Technology | Computers |
| 3600–3659, 3690–3699 | Industrials | Electrical equipment |
| 3660–3679 | Technology | Comms equipment, semiconductors, components |
| 3710–3716, 3750–3799 | Consumer Discretionary | Motor vehicles, other transport equipment |
| 3720–3729, 3760–3769 | Industrials | Aerospace and defense |
| 3800–3839, 3860–3899 | Technology / Industrials | Instruments: check case by case |
| 3840–3851 | Health Care | Medical devices |
| 3900–3999 | Consumer Discretionary | Misc. manufacturing |
| 4000–4799 | Industrials | Transportation |
| 4800–4899 | Communication | Telecom, broadcasting, cable |
| 4900–4949, 4960–4991 | Utilities | Electric, gas, water |
| 4950–4959 | Industrials | Waste and sanitary services |
| 5000–5199 | Industrials | Wholesale |
| 5200–5399, 5500–5999 | Consumer Discretionary | Retail |
| 5400–5499 | Consumer Staples | Food stores |
| 6000–6199 | Banks | Banks and credit institutions |
| 6200–6299 | Capital Markets | Brokers, exchanges, asset managers |
| 6300–6411 | Insurance | |
| 6500–6553 | Real Estate | |
| 6798 | Real Estate | REITs (`is_reit=true`) |
| 6722, 6726, 6770 | (kind: fund or spac) | Excluded by default |
| 7000–7099 | Consumer Discretionary | Hotels |
| 7200–7299 | Consumer Discretionary | Personal services |
| 7370–7379 | Technology | Software and IT services |
| 7300–7369, 7380–7399 | Industrials | Business services |
| 7800–7899 | Communication | Motion pictures, entertainment |
| 7900–7999 | Consumer Discretionary | Recreation |
| 8000–8099 | Health Care | Health services |
| 8700–8799 | Industrials | Engineering and management services (biotech labs under 8731: check) |
| other | Unclassified | Shown with a warning in the coverage report |

## Appendix D: test tickers (fixtures and acceptance)

| Ticker | Why it's in the set |
|---|---|
| AAPL | Clean US-GAAP, September FY, large buybacks |
| MSFT | June FY |
| NVDA | 52/53-week FY ending late January, fast growth |
| KO | December FY, consumer staples, dividends |
| MU | Cyclical, recent losses, August/September FY |
| KHC | Large goodwill and impairments |
| RIVN | Loss-maker: negative EBIT, NI and FCF |
| SBUX | Negative equity |
| XOM | Energy, large capex |
| F | Captive finance arm, so debt and EV look extreme. Tests flags, not fixes |
| JPM | Bank: n/m rules |
| O | REIT |
| BRK.B / BRK.A | Two share classes at very different prices |
| GOOGL / GOOG | Two share classes at similar prices, one CIK |
| TSM | 20-F, IFRS, TWD, ADR |
| ASML | 20-F, EUR. Check whether its XBRL is us-gaap or ifrs-full and record it |
| (SPAC) | Picked at fixture time from current SIC 6770 filers |
| (recent IPO) | Picked at fixture time: fewer than 8 quarters of XBRL history |
| (FY change) | Picked at fixture time, if one is findable via submissions |

## Appendix E: glossary

| Term | Meaning |
|---|---|
| XBRL | The machine-readable tagging in SEC filings. Each number is a "fact" with a tag, unit, period and filing. |
| CIK | The SEC's permanent company ID. Tickers change; CIKs don't. |
| Accession number | The ID of one filing (for example `0000320193-25-000079`). It's how Glint links to sources. |
| us-gaap / ifrs-full / dei | Taxonomies: US accounting tags, international accounting tags, and cover-page tags. |
| Duration vs instant | Flows cover a period (revenue). Balances are a point in time (cash). |
| TTM / MRQ / FY | Trailing twelve months, most recent quarter (balance sheet), fiscal year. |
| pp | Percentage points: the difference between two percentages. |
| n/m | Not meaningful: a value exists in principle, but this formula breaks for this company. |
| EV | Enterprise value = equity value + debt + preferred + minority interest − cash. |
| NOPAT / ROIC | Operating profit after tax, and the return it earns on the capital invested. |
| Survivorship bias | Testing only companies that still exist, which flatters results. |
| Look-ahead bias | Using information that wasn't public yet on the test date. |
| Point-in-time (PIT) | Data exactly as it was known on a past date. |
| Worktree | A separate checkout and branch of the same repo, so parallel Claude sessions don't collide. |
| Contract | A shared shape (DSL, API model, DB schema) that parallel work depends on. It changes only by protocol. |

## Appendix F: sources (checked 28 Oct 2026)

- [SEC: EDGAR Application Programming Interfaces](https://www.sec.gov/page/sec-api-documentation): bulk `companyfacts.zip` and `submissions.zip` URLs, rebuilt nightly around 03:00 ET, and the frames API.
- [SEC: Accessing EDGAR Data](https://www.sec.gov/os/accessing-edgar-data): the 10 requests/second ceiling and the User-Agent with a contact address.
- [Claude Code docs: Run parallel sessions with worktrees](https://code.claude.com/docs/en/worktrees): `--worktree`, `.claude/worktrees/`, `worktree-<name>` branches, `.worktreeinclude`, base branch, cleanup and subagent isolation.
- [Massive knowledge base: Free Basic plan timing](https://massive.com/knowledge-base/article/on-the-free-basic-plan-when-can-i-pull-the-previous-trading-days-data): 5 requests/min, end-of-day, previous days only.
- [FISD: Polygon.io is now Massive](https://fisd.net/polygon-io-is-now-massive): renamed effective 30 Oct 2025, with existing APIs and accounts continuing to work.
- [QVeris free stock API comparison (updated Aug 2026)](https://api.qveris.ai/guides/stock-api-free-comparison): context on free-tier limits across providers.
- Preset lineage (books and papers, no links needed):
  - Greenblatt, *The Little Book That Beats the Market* (2005)
  - Piotroski, "Value Investing: The Use of Historical Financial Statement Information to Separate Winners from Losers," *Journal of Accounting Research* (2000)
  - Sloan, "Do Stock Prices Fully Reflect Information in Accruals and Cash Flows about Future Earnings?", *The Accounting Review* (1996)
  - Altman, "Financial Ratios, Discriminant Analysis and the Prediction of Corporate Bankruptcy," *Journal of Finance* (1968)
  - Graham, *The Intelligent Investor*
  - Faber, *Shareholder Yield* (2013)

*End of plan.*
