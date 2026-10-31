# Metric dictionary

<!-- GENERATED from config/metrics.yaml by `make docs`. Do not edit by hand. -->

Units: `usd` · `frac` (0.15 = 15.0%) · `pp` (percentage points, stored as a fraction) · `x` (multiple) · `days` · `score` · `bool`. Better: ↑ higher · ↓ lower · · neutral.

## Size and liquidity

| id | Name | Definition | Inputs | Unit | Better | Tier | Basis | P | n/m for | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| `price` | Price | Last close of the primary ticker (the most liquid common class). On its own date the unadjusted and split-adjusted closes are the same. STALE_DATA if the last bar is more than 7 days before the build's price date. | close | usd | · | price | daily | P0 | — | live |
| `market_cap` | Market cap | Unadjusted close × shares outstanding (§4.3 rules 11–12): the latest cover-page count (else balance-sheet, else diluted weighted count, DERIVED_INPUT), adjusted for splits between the count's date and the price date. Multi-class companies in config/share_classes.yaml (Berkshire): Σ class shares × that class's own close. STALE_DATA if the share count is more than a year older than the latest balance sheet. | close, shares_outstanding | usd | · | price | mixed | P0 | foreign_filers | live |
| `enterprise_value` | Enterprise value | market_cap + total_debt + preferred + minority_interest − cash − st_investments (MRQ balances). Preferred, minority interest and short-term investments not tagged on the balance sheet count as none (noted); total_debt must be tagged. Operating leases excluded from debt. | market_cap, total_debt, preferred, minority_interest, cash, st_investments | usd | · | price | mixed | P0 | banks, insurance, capital_markets, foreign_filers | live |
| `revenue_ttm` | Revenue (TTM) | Sum of the last 4 discrete quarters (contiguous), or the FY if the latest period is a fiscal year. | revenue | usd | · | sec | ttm | P0 | — | live |
| `avg_dollar_volume_3m` | Avg $ volume (3m) | mean(close × volume) over the last 63 sessions. Null (INSUFFICIENT_HISTORY) with fewer sessions. | close, volume | usd | ↑ | price | daily | P0 | — | live |

## Valuation

| id | Name | Definition | Inputs | Unit | Better | Tier | Basis | P | n/m for | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| `pe_ttm` | P/E (TTM) | market_cap / net_income_ttm. Null (NEGATIVE_DENOMINATOR) if NI ≤ 0. | market_cap, net_income | x | ↓ | price | mixed | P0 | foreign_filers | live |
| `earnings_yield` | Earnings yield | net_income_ttm / market_cap. Keeps negatives, so losses rank last. | net_income, market_cap | frac | ↑ | price | mixed | P0 | foreign_filers | live |
| `ev_ebit` | EV/EBIT | enterprise_value / ebit_ttm (EBIT = reported operating income). Null (NEGATIVE_DENOMINATOR) if EBIT ≤ 0. | enterprise_value, operating_income | x | ↓ | price | mixed | P0 | banks, insurance, capital_markets, foreign_filers | live |
| `ebit_ev` | EBIT/EV | ebit_ttm / enterprise_value. Null (NEGATIVE_DENOMINATOR) if EV ≤ 0. Keeps negative EBIT. | operating_income, enterprise_value | frac | ↑ | price | mixed | P0 | banks, insurance, capital_markets, foreign_filers | live |
| `ev_ebitda` | EV/EBITDA | enterprise_value / ebitda_ttm (EBITDA = operating income + D&A). Null (NEGATIVE_DENOMINATOR) if EBITDA ≤ 0. | enterprise_value, ebitda | x | ↓ | price | mixed | P0 | banks, insurance, capital_markets, foreign_filers | live |
| `ev_sales` | EV/Sales | enterprise_value / revenue_ttm. | enterprise_value, revenue | x | ↓ | price | mixed | P0 | banks, insurance, capital_markets, foreign_filers | live |
| `p_fcf` | P/FCF | market_cap / fcf_ttm (FCF = CFO − capex). Null (NEGATIVE_DENOMINATOR) if FCF ≤ 0. | market_cap, fcf | x | ↓ | price | mixed | P1 | foreign_filers | live |
| `fcf_yield` | FCF yield | fcf_ttm / market_cap. Keeps negatives. | fcf, market_cap | frac | ↑ | price | mixed | P0 | foreign_filers | live |
| `pb` | P/B | market_cap / equity (MRQ). Null (NEGATIVE_DENOMINATOR) if equity ≤ 0. | market_cap, equity | x | ↓ | price | mixed | P0 | foreign_filers | live |
| `dividend_yield` | Dividend yield | dividends_paid_ttm / market_cap (dividends are a positive outflow in XBRL). Untagged dividends / buybacks / issuance count as none (noted) when the period's cash-flow statement is tagged (CFO present); otherwise MISSING_INPUT. | dividends_paid, market_cap | frac | ↑ | price | mixed | P0 | foreign_filers | live |
| `buyback_yield` | Net buyback yield | (buybacks_ttm − stock_issued_ttm) / market_cap. Untagged dividends / buybacks / issuance count as none (noted) when the period's cash-flow statement is tagged (CFO present); otherwise MISSING_INPUT. | buybacks, stock_issued, market_cap | frac | ↑ | price | mixed | P0 | foreign_filers | live |
| `shareholder_yield` | Shareholder yield | dividend_yield + buyback_yield. Excludes debt paydown (unlike Faber's version). | dividend_yield, buyback_yield | frac | ↑ | price | mixed | P0 | foreign_filers | live |
| `ncav_to_mcap` | NCAV / market cap | (current_assets − total_liabilities) / market_cap (MRQ balances). | current_assets, total_liabilities, market_cap | frac | ↑ | price | mixed | P0 | foreign_filers | live |

## Profitability and returns

| id | Name | Definition | Inputs | Unit | Better | Tier | Basis | P | n/m for | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| `gross_margin` | Gross margin | gross_profit_ttm / revenue_ttm. Gross profit is derived as revenue − cost_of_revenue when untagged (DERIVED_INPUT). | gross_profit, revenue | frac | ↑ | sec | ttm | P0 | banks, insurance, capital_markets | live |
| `operating_margin` | Operating margin | ebit_ttm / revenue_ttm (EBIT = reported operating income). | operating_income, revenue | frac | ↑ | sec | ttm | P0 | — | live |
| `ebitda_margin` | EBITDA margin | ebitda_ttm / revenue_ttm (EBITDA = operating income + D&A from the cash-flow statement). | ebitda, revenue | frac | ↑ | sec | ttm | P1 | — | live |
| `net_margin` | Net margin | net_income_ttm / revenue_ttm. | net_income, revenue | frac | ↑ | sec | ttm | P0 | — | live |
| `fcf_margin` | FCF margin | fcf_ttm / revenue_ttm (FCF = CFO − capex). | fcf, revenue | frac | ↑ | sec | ttm | P0 | — | live |
| `roe` | ROE | net_income_ttm / average equity, where average = (MRQ + instant nearest 1 year earlier, ±45 days) / 2. Null (NEGATIVE_DENOMINATOR) if average equity ≤ 0. | net_income, equity | frac | ↑ | sec | mixed | P0 | — | live |
| `roa` | ROA | net_income_ttm / average total_assets ((MRQ + 1 year earlier) / 2). | net_income, total_assets | frac | ↑ | sec | mixed | P0 | — | live |
| `roic` | ROIC | nopat_ttm / average invested capital. NOPAT = EBIT × (1 − t); t = income_tax / pretax_income clamped to [0, 35%]; if pretax income ≤ 0, t = 21% with note ASSUMED_TAX_RATE. Invested capital = total_debt + equity + minority_interest − cash − st_investments, averaged over MRQ and the balance sheet about a year earlier (untagged minority interest and short-term investments count as none); null (NEGATIVE_DENOMINATOR) if the average ≤ 0. | operating_income, income_tax, pretax_income, total_debt, equity, minority_interest, cash, st_investments | frac | ↑ | sec | mixed | P0 | banks, insurance, capital_markets | live |
| `greenblatt_roc` | Return on capital (Greenblatt) | ebit_ttm / (net_working_capital + net_ppe), MRQ balances. NWC = (current_assets − cash − st_investments) − (current_liabilities − debt_current); untagged short-term investments and current debt count as none. Null (NEGATIVE_DENOMINATOR) if the denominator ≤ 0. | operating_income, current_assets, cash, st_investments, current_liabilities, debt_current, ppe_net | frac | ↑ | sec | mixed | P0 | banks, insurance, capital_markets | live |
| `cash_conversion` | Cash conversion | cfo_ttm / net_income_ttm. Null (NEGATIVE_DENOMINATOR) if NI ≤ 0. | cfo, net_income | x | ↑ | sec | ttm | P0 | — | live |
| `sbc_to_revenue` | SBC / revenue | sbc_ttm / revenue_ttm. | sbc, revenue | frac | ↓ | sec | ttm | P0 | — | live |
| `fcf_after_sbc_margin` | FCF after SBC margin | (fcf_ttm − sbc_ttm) / revenue_ttm. | fcf, sbc, revenue | frac | ↑ | sec | ttm | P1 | — | live |

## Growth

| id | Name | Definition | Inputs | Unit | Better | Tier | Basis | P | n/m for | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| `revenue_growth_yoy` | Revenue growth (YoY) | revenue_ttm / revenue_ttm_1y_ago − 1. Null (NEGATIVE_DENOMINATOR) if the prior value ≤ 0. | revenue | frac | ↑ | sec | ttm | P0 | — | live |
| `revenue_cagr_3y` | Revenue CAGR (3y) | (revenue_FY0 / revenue_FY−3)^(1/3) − 1. Null (NEGATIVE_DENOMINATOR) if the start ≤ 0; INSUFFICIENT_HISTORY with fewer than 4 FYs. | revenue | frac | ↑ | sec | fy | P0 | — | live |
| `revenue_cagr_5y` | Revenue CAGR (5y) | (revenue_FY0 / revenue_FY−5)^(1/5) − 1. Null if the start ≤ 0 or fewer than 6 FYs. | revenue | frac | ↑ | sec | fy | P1 | — | live |
| `eps_growth_yoy` | EPS growth (YoY) | Computed from TTM net income, not reported EPS: (net_income_ttm / diluted shares) ÷ the same a year earlier − 1. Diluted shares = the weighted count for the quarter ending at the TTM end, or the fiscal-year count at a fiscal year end. Preferred dividends are not subtracted. Null (NEGATIVE_DENOMINATOR) if the prior EPS ≤ 0. | net_income, diluted_shares | frac | ↑ | sec | ttm | P0 | — | live |
| `ebit_growth_yoy` | EBIT growth (YoY) | ebit_ttm / ebit_ttm_1y_ago − 1. Null (NEGATIVE_DENOMINATOR) if the prior value ≤ 0. | operating_income | frac | ↑ | sec | ttm | P1 | — | live |
| `fcf_growth_yoy` | FCF growth (YoY) | fcf_ttm / fcf_ttm_1y_ago − 1. Null (NEGATIVE_DENOMINATOR) if the prior value ≤ 0. | fcf | frac | ↑ | sec | ttm | P1 | — | live |
| `gross_margin_change_yoy` | Gross margin change | gross_margin − gross_margin_1y_ago (TTM), in percentage points stored as a fraction. | gross_margin | pp | ↑ | sec | ttm | P0 | banks, insurance, capital_markets | live |
| `operating_margin_change_yoy` | Operating margin change | operating_margin − operating_margin_1y_ago (TTM), in percentage points stored as a fraction. | operating_margin | pp | ↑ | sec | ttm | P0 | — | live |
| `share_count_change_yoy` | Share count change | diluted_shares (latest discrete quarter) / same quarter 1 year ago − 1. | diluted_shares | frac | ↓ | sec | q | P0 | — | live |
| `rule_of_40` | Rule of 40 | revenue_growth_yoy + fcf_margin. | revenue_growth_yoy, fcf_margin | frac | ↑ | sec | ttm | P0 | — | live |

## Balance sheet and health

| id | Name | Definition | Inputs | Unit | Better | Tier | Basis | P | n/m for | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| `net_debt` | Net debt | total_debt − cash − st_investments (negative = net cash; untagged short-term investments count as none). Operating leases excluded from debt. | total_debt, cash, st_investments | usd | ↓ | sec | mrq | P0 | — | live |
| `net_debt_to_ebitda` | Net debt / EBITDA | net_debt / ebitda_ttm. Null (NEGATIVE_DENOMINATOR) if EBITDA ≤ 0. | net_debt, ebitda | x | ↓ | sec | mixed | P0 | banks, insurance, capital_markets, foreign_filers | live |
| `debt_to_equity` | Debt / equity | total_debt / equity. Null (NEGATIVE_DENOMINATOR) if equity ≤ 0. | total_debt, equity | x | ↓ | sec | mrq | P0 | — | live |
| `current_ratio` | Current ratio | current_assets / current_liabilities. | current_assets, current_liabilities | x | ↑ | sec | mrq | P0 | banks, insurance, capital_markets | live |
| `quick_ratio` | Quick ratio | (cash + st_investments + receivables) / current_liabilities (untagged short-term investments count as none). | cash, st_investments, receivables, current_liabilities | x | ↑ | sec | mrq | P1 | banks, insurance, capital_markets | live |
| `interest_coverage` | Interest coverage | ebit_ttm / interest_expense_ttm. Null (NO_INTEREST_EXPENSE) if no interest expense is reported for the TTM, or it is zero. | operating_income, interest_expense | x | ↑ | sec | ttm | P0 | — | live |
| `altman_z` | Altman Z (1968) | 1.2·WC/TA + 1.4·RE/TA + 3.3·EBIT/TA + 0.6·MktCap/TL + 1.0·Sales/TA, with WC = current_assets − current_liabilities. Balances MRQ, EBIT and sales TTM. n/m for financials and REITs. | current_assets, current_liabilities, total_assets, retained_earnings, operating_income, market_cap, total_liabilities, revenue | score | ↑ | price | mixed | P1 | banks, insurance, capital_markets, reits, foreign_filers | live |
| `cash_to_mcap` | Cash / market cap | (cash + st_investments) / market_cap (untagged short-term investments count as none). | cash, st_investments, market_cap | frac | ↑ | price | mixed | P0 | foreign_filers | live |
| `goodwill_to_assets` | Goodwill + intangibles / assets | (goodwill + intangibles) / total_assets. | goodwill, intangibles, total_assets | frac | ↓ | sec | mrq | P1 | — | live |

## Efficiency and reinvestment

| id | Name | Definition | Inputs | Unit | Better | Tier | Basis | P | n/m for | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| `asset_turnover` | Asset turnover | revenue_ttm / average total_assets. | revenue, total_assets | x | ↑ | sec | mixed | P1 | — | live |
| `dso` | Days sales outstanding | receivables (MRQ) / revenue_ttm × 365. | receivables, revenue | days | ↓ | sec | mixed | P1 | — | live |
| `dio` | Days inventory | inventory (MRQ) / cost_of_revenue_ttm × 365. | inventory, cost_of_revenue | days | ↓ | sec | mixed | P1 | banks, insurance, capital_markets | live |
| `dpo` | Days payables | accounts_payable (MRQ) / cost_of_revenue_ttm × 365. | accounts_payable, cost_of_revenue | days | · | sec | mixed | P1 | banks, insurance, capital_markets | live |
| `cash_conversion_cycle` | Cash conversion cycle | dso + dio − dpo. | dso, dio, dpo | days | ↓ | sec | mixed | P1 | banks, insurance, capital_markets | live |
| `capex_to_revenue` | Capex / revenue | capex_ttm / revenue_ttm (capex is a positive outflow in XBRL). | capex, revenue | frac | · | sec | ttm | P1 | — | live |
| `capex_to_dna` | Capex / D&A | capex_ttm / dna_ttm. | capex, dna | x | · | sec | ttm | P1 | — | live |

## Quality and accounting

| id | Name | Definition | Inputs | Unit | Better | Tier | Basis | P | n/m for | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| `piotroski_f` | Piotroski F-score | The 9 binary tests of Piotroski (2000), latest FY vs prior FY, scaled as in the paper by total assets at the start of each year: ROA > 0, CFO > 0, ΔROA > 0, CFO > NI, Δ(long-term debt / average assets) < 0, Δcurrent ratio > 0, diluted shares not up, Δgross margin > 0, Δasset turnover > 0. Null if any input is missing (long-term debt must be tagged). The 9 parts are stored in metric_history as piotroski_f.<test>. n/m for banks and insurers. | net_income, total_assets, cfo, debt_noncurrent, current_assets, current_liabilities, diluted_shares, gross_profit, revenue | score | ↑ | sec | fy | P0 | banks, insurance | live |
| `accruals_ratio` | Accruals ratio (Sloan-style) | (net_income_ttm − cfo_ttm) / average total_assets. | net_income, cfo, total_assets | frac | ↓ | sec | mixed | P0 | — | live |
| `payout_ratio` | Payout ratio | dividends_paid_ttm / net_income_ttm. Null (NEGATIVE_DENOMINATOR) if NI ≤ 0. Untagged dividends / buybacks / issuance count as none (noted) when the period's cash-flow statement is tagged (CFO present); otherwise MISSING_INPUT. | dividends_paid, net_income | frac | · | sec | ttm | P1 | — | live |
| `fcf_payout_ratio` | FCF payout | dividends_paid_ttm / fcf_ttm. Null (NEGATIVE_DENOMINATOR) if FCF ≤ 0. Untagged dividends / buybacks / issuance count as none (noted) when the period's cash-flow statement is tagged (CFO present); otherwise MISSING_INPUT. | dividends_paid, fcf | frac | ↓ | sec | ttm | P0 | — | live |
| `dps_no_cut_5y` | No dividend cut (5y) | True if dividends per share declared never fell by more than 1% year on year across the last 5 FYs (4 comparisons). Null (INSUFFICIENT_HISTORY) with fewer than 5 FYs, or (MISSING_INPUT) if a year's value is untagged. | dps_declared | bool | ↑ | sec | fy | P0 | — | live |

## Price and momentum

| id | Name | Definition | Inputs | Unit | Better | Tier | Basis | P | n/m for | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| `return_1m` | Price return (1m) | Split-adjusted close / close 21 sessions ago − 1. Price return only (excludes dividends). Null (INSUFFICIENT_HISTORY) with fewer than 21 sessions. | close | frac | · | price | daily | P0 | — | live |
| `return_3m` | Price return (3m) | Split-adjusted close / close 63 sessions ago − 1. Price return only (excludes dividends). Null (INSUFFICIENT_HISTORY) with fewer than 63 sessions. | close | frac | · | price | daily | P0 | — | live |
| `return_6m` | Price return (6m) | Split-adjusted close / close 126 sessions ago − 1. Price return only (excludes dividends). Null (INSUFFICIENT_HISTORY) with fewer than 126 sessions. | close | frac | · | price | daily | P0 | — | live |
| `return_12m` | Price return (12m) | Split-adjusted close / close 252 sessions ago − 1. Price return only (excludes dividends). Null (INSUFFICIENT_HISTORY) with fewer than 252 sessions. | close | frac | · | price | daily | P0 | — | live |
| `momentum_12_1` | 12–1 momentum | close at t−21 / close at t−252 − 1 (skips the latest month). Price return only. | close | frac | ↑ | price | daily | P1 | — | live |
| `pct_from_52w_high` | Off 52-week high | close / max(close over 252 sessions) − 1. | close | frac | · | price | daily | P0 | — | live |
| `volatility_1y` | Volatility (1y) | stdev(daily log returns over 252 sessions) × √252. | close | frac | ↓ | price | daily | P1 | — | live |

## Data quality

| id | Name | Definition | Inputs | Unit | Better | Tier | Basis | P | n/m for | Status |
|---|---|---|---|---|---|---|---|---|---|---|
| `data_coverage` | Coverage | Share of the 20 core line items (§4.6) present for the latest TTM/MRQ. | revenue, cost_of_revenue, operating_income, pretax_income, income_tax, net_income, cfo, capex, dna, sbc, cash, current_assets, total_assets, current_liabilities, total_liabilities, total_debt, equity, receivables, inventory, shares_outstanding | frac | ↑ | sec | build | P0 | — | live |
| `days_since_filing` | Days since last filing | SEC data date of the build − latest 10-K/10-KT/10-Q/10-QT/20-F/40-F filing date. | filings | days | ↓ | sec | build | P0 | — | live |
| `flag_count` | Flags | Number of flags raised (§2.10). | flags | score | ↓ | sec | build | P0 | — | live |
