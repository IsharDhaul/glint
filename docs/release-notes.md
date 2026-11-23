# Glint v0.1.0 release notes

Fundamentals-first US stock screener: SEC XBRL filings (tier 1), end-of-day prices (labelled
tier 2), every metric with its formula, inputs, period basis and unit. Educational tool, not
investment advice.

Release build: ⟨build id⟩ (SEC bulk files of ⟨date⟩, prices to ⟨date⟩). Values marked ⟨…⟩
are filled from that build; none is an estimate.

## §1.7 success criteria

| Criterion | Evidence | Status |
|---|---|---|
| One command (`glint refresh`) rebuilds everything; if it fails, the previous build stays live | ⟨refresh report: stages, timings⟩; build-then-swap tested (`tests/pipeline/test_runner.py`), kill test (WT-07) | ⟨⟩ |
| Universe built, real counts by exchange, sector and kind recorded | ⟨`glint universe --summary` on the release build⟩ | ⟨⟩ |
| Every P0 metric live and shows its definition | ⟨registry: P0 count, all `live`; `docs/metrics.md`; UI ⓘ⟩ | ⟨⟩ |
| Core-metric coverage ≥ 90% (non-financial US-GAAP 10-K filers, last 15 months); real figure recorded | ⟨`glint financials --coverage` on the release build⟩ (WT-03 recorded 83.6% on 2026-10-30, with its causes) | ⟨⟩ |
| `POST /api/screen` p95 < 300 ms, full universe, 10 filters | ⟨`make perf` / `glint smoke --perf`⟩ | ⟨⟩ |
| 30 golden values hand-checked against filings, passing in tests | `engine/tests/golden/golden_values.csv`, `tests/golden/test_golden_filings.py`: ⟨n⟩ of 30 filled and passing | ⟨⟩ |
| 12 presets working, each with its definition and source | ⟨`glint smoke` preset checks; `/presets`⟩ | ⟨⟩ |
| Every null in the snapshot has a reason code (enforced by a test) | `tests/metrics/test_stage.py::test_every_null_has_exactly_one_reason` (fixture build); ⟨check on the release build⟩ | ⟨⟩ |
| Used for one real Nexus idea-generation session; what was missing logged | ⟨v1 priority list below⟩ | ⟨⟩ |

## The numbers

- Universe: ⟨companies⟩; default universe ⟨n⟩; excluded by reason ⟨…⟩.
- Coverage (core metrics, TTM/MRQ): ⟨…⟩.
- P0 null rates, domestic non-financials: ⟨`glint audit`⟩.
- Refresh timings: cold ⟨⟩, warm ⟨⟩; budgets §4.8.
- Screen latency: p95 ⟨⟩ ms (budget 300 ms).

## Verification

- Golden values: ⟨30⟩ filing values (10 companies × revenue, net income, total assets) plus the
  earlier hand-checked rows; 20 metric spot-checks (`tests/golden/spot_checks.csv`) ⟨agree / explained⟩.
- Full review against SPEC §1.5 and §1.7: ⟨findings and the PRs that fixed them⟩.

## Known limits

See `docs/known-limits.md`.

## v1 priority list (from real use)

⟨from the Nexus session⟩
