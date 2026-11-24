# Glint v0.1.0 release notes

Fundamentals-first US stock screener: SEC XBRL filings (tier 1), end-of-day prices (labelled
tier 2), every metric with its formula, inputs, period basis and unit. Educational tool, not
investment advice.

Release build: `20261123T210447Z` (SEC bulk files of 2026-11-21: SEC had not republished them on
2026-11-23; prices to 2026-11-20, the last completed session). Values marked ⟨…⟩ are still to
come; none is an estimate.

## §1.7 success criteria

| Criterion | Evidence | Status |
|---|---|---|
| One command (`glint refresh`) rebuilds everything; if it fails, the previous build stays live | Release build: every stage ok, 2,743 s (report `data/reports/20261123T210447Z.md`); build-then-swap with an atomic pointer (`pipeline/swap.py`, `tests/pipeline/test_runner.py`), kill test (WT-07) | ✅ |
| Universe built, real counts by exchange, sector and kind recorded | `glint universe --summary` on the release build, below | ✅ |
| Every P0 metric live and shows its definition | 52 of 52 P0 metrics `live` (71 in the registry, all with definition, inputs, basis, unit); `docs/metrics.md`; shown in the picker, column ⓘ and /metrics. The UI shows Glint's line items, not XBRL tags (known-limits) | ✅ |
| Core-metric coverage ≥ 90% (non-financial US-GAAP 10-K filers, last 15 months); real figure recorded | `glint financials --coverage`, default universe domestic non-financials (n = 3,414; the default universe already leaves out annual reports older than 15 months): **83.8%** at TTM/MRQ, 84.6% at the latest FY (83.6% on 2026-10-30). Gaps by reason: MISSING_INPUT 14,338, INSUFFICIENT_HISTORY 3,638, NOT_APPLICABLE_SECTOR 2,819 | ❌ below target; recorded, and v0.1.0 ships with it (user decision 2026-11-23: the spec calls this "a target to measure; the real figure gets recorded"); raising it is v1 work |
| `POST /api/screen` p95 < 300 ms, full universe, 10 filters | `glint smoke --perf` on the release build: p50 53.2 ms, **p95 53.7 ms**, 40 runs, 10 filters with near misses (company page p95 9.8 ms, budget 150) | ✅ |
| 30 golden values hand-checked against filings, passing in tests | `engine/tests/golden/golden_values.csv`, `tests/golden/test_golden_filings.py`: **30 of 30** filled and passing (10 companies × revenue, net income, total assets: MSFT, JPM, MU, SBUX, O, KHC, GOOGL, RIVN, BRK.B, TSM), each equal to Glint's value. How they were read, as `verified_by` records it: all 30 read from the filing by Claude (claude.ai) and confirmed by the user ("claude-chat, confirmed by Ishar"), not read by the user alone; the four older rows no person had checked (WAT, AVEX, DUOL, POWI) were rechecked the same way. The CSV's 70 rows: 36 verified by the user, 34 by claude-chat with the user's confirmation; `lookup --pending` and `--recheck` list nothing | ✅ (with the reading method stated) |
| 12 presets working, each with its definition and source | `glint smoke` 45/45 on the release build (every preset runs); each preset JSON has `summary`, `how_to_read`, `source` | ✅ |
| Every null in the snapshot has a reason code (enforced by a test) | `tests/metrics/test_stage.py::test_every_null_has_exactly_one_reason` (fixture build); release build checked directly: 309,940 null cells across 71 metrics, **0** without a reason code, 0 with two. Not enforced at build time (known-limits) | ✅ |
| Used for one real Nexus idea-generation session; what was missing logged | ⟨v1 priority list below⟩ | ⟨⟩ |

## The numbers

- **Universe:** 7,988 companies with a ticker; default universe 5,216 (4,128 domestic, 1,088
  foreign). Left out: not on a default exchange 1,958, not an operating company 704 (fund 429,
  SPAC 337, no listed common stock 24), no XBRL facts 110. By kind: operating 7,198. Exchanges
  include TXSE (10, all in the default universe). Up-Cs in the default universe: 92 (44 more on
  the review list).
- **Coverage (core mean of 20 line items, default universe):** domestic non-financial 83.8%
  (TTM/MRQ) / 84.6% (FY); financial 59.2% / 59.9%; foreign 82.0% / 81.8%. Lowest domestic
  items at TTM/MRQ: inventory 54.8%, cost of revenue 61.2%, total debt 61.7%, receivables 64.8%,
  capex 73.0% (inventory and receivables are absent for many service businesses).
- **P0 null rates, domestic non-financials (n = 3,414):** enterprise value 42.8% (48.0% on
  2026-10-31), net debt 40.7%, debt/equity 47.6%, ROIC 65.7%, interest coverage 50.7%, P/E 50.7%
  (mostly NEGATIVE_DENOMINATOR, losses), gross margin 37.9%, market cap 1.3%, price 0.1%.
- **Refresh timings (release build):** 2,743 s in all, of which download_sec 2,367 s (the one-off
  re-fetch of every cover page and the older 10-Ks after #55; later runs fetch only new
  filings), financials 336 s, companies 30 s, metrics 8 s.
- **Screen latency:** p95 53.7 ms (budget 300 ms); company page p95 9.8 ms (budget 150 ms).

## Verification

- Golden values: 30 filing values (10 companies × revenue, net income, total assets) plus the
  earlier hand-checked rows, all passing (see §1.7 for how each was read); 20 metric spot-checks (`tests/golden/spot_checks.csv`) ⟨agree / explained⟩.
- Full review against SPEC §1.5 and §1.7 (a separate read-only reviewer, given the code and the SPEC):
  no P0. Fixed before v0.1.0 in #72: late-filer and fiscal-year-change rules now read
  `config/thresholds.yaml` (they had been hard-coded), and flag questions are built from their own
  thresholds, with one stale-filing number (principle 8). Deferred to v1, listed in
  `docs/known-limits.md`: accounting standard not shown, XBRL tags not in the UI, universe
  defaults in code, excluded shown as a total, null-reason rule enforced only in tests, verdict-like
  preset wording (WT-11.md 2026-11-23).

## Known limits

See `docs/known-limits.md`.

## v1 priority list (from real use)

⟨from the Nexus session⟩
