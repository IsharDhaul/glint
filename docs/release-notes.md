# Glint v0.3.0 release notes

Milestone M8, "Paper fund, you approve": watch the agents debate a trade, approve or reject it,
see the fill, NAV against SPY and the hash-chained ledger. Paper only: nothing in Glint can move
real money. Educational tool, not investment advice.

The paper fund (WT-26), the agent room (WT-33) and their pages (WT-48, WT-49) were built on
recordings and synthetic builds. v0.3.0 is the first time they ran on the real build with a live
model, and the first decision on the paper fund was Ishar's (WT-54). Screens of the pitch, the decided
debate and the fund after the fill: docs/decisions/WT-54/.

## The first decision

| What | Evidence |
|---|---|
| Fund | `ab96b795…`, $1,000,000 on 2026-12-03 (build `20261205T221429Z`), mandate v1, human mode |
| Debate | `21b15769…`, ADBE, from the Quality compounders screen: analyst buy 8.0% → limit check passed (largest 15.0%) → risk up to 5.0% → analyst 5.0% → limit check passed → PM approves 5.0%. Four turns, all grounded first time, $0.1748 |
| Decision | Ishar approved at 5.0% on 2026-12-07 (relayed by message, entered with `glint fund run --approve`; see docs/decisions/WT-54.md). Decision-time limit check passed. Order: buy 229 ADBE |
| Day 0 of the autonomy gate (D8) | 2026-12-07. The 90-day test can first pass on 2027-03-07, with at least 20 reviewed decisions |
| Fill | Buy 229 ADBE at 220.6903, the 2026-12-08 close of 220.58 plus 5.0 bps slippage: $50,538.08. The broker never fills at a close before the decision |
| NAV against SPY | $999,974.74 at the 2026-12-08 close (−0.00%), cash 94.9%, ADBE 5.1%. SPY −2.00% over the same sessions (price return only) |
| Ledger | 13 events, hash chain verified; invariants hold over 4 sessions and 1 fill (`glint fund ledger --tail 5` in docs/decisions/WT-54/ledger-tail5.txt) |

## What changed in v0.3.0 (WT-54)

- **Grounding: verbatim quotes.** A verdict phrase inside a word-for-word quote of the inputs passes when the quote opens where a sentence of the source opens and says more than the phrase. Anything outside the quote is still checked; a scare-quoted verdict, or a fragment lifted from mid-sentence, is still a verdict.
- **Written pitches.** `glint pitch TICKER` asks a model for five sections (thesis, variant view, catalysts, risks, what would change our mind), each checked so every figure is the report's; a section that fails keeps its figures and says why. About $0.05 a pitch. `--no-llm` and a missing key give the plain pitch; the deck exports either way.
- **The agent room shares one prompt across roles.** One system prompt and one answer format for the analyst, risk manager and PM, so the prompt cache reaches across turns: a cold debate went from $0.1766 to about $0.10.
- **Exit triggers in words.** The agents read "a stop-loss at −25.0% since the fill" and "trails SPY's by 15.0%", not `stop_loss:-0.25`, and write it that way.
- **The room page** follows the debate's event stream instead of polling, starts a debate from the page (with the month's spend and the per-run cap), keeps the decision bar to one row on a phone, and names the research report its figures came from.
- **`glint fund ledger`** prints details for proposals, limit checks and decisions, and names who decided: you, the PM, the limit checker, or the room when it stopped on an error.
- **Pitch decks fit their slides.** Tiles, flags, DCF rows and charts are drawn only where there's room under the words; the rest stays in the report the source line names.
- **The first live debate replays offline**: its world (report, day-one fund, prices) is frozen in the tests and recorded once, so the room is tested on a real company.

## Verification

- `make check` on the release commit (6efebba): engine 2,706 passed (10 skipped), web 981 passed; ruff and pyright clean.
- `glint smoke` on the release build: **50/50**.
- `make eval-agents`: 5/5 passed, $0.3224 (`evals/agents/results/2026-12-08.json`): limits hold from scratch, every stored turn re-grounds offline, a planted invented figure is never stored, a company without a report is skipped before any call.
- Replays with no network: `agents_suite_run`, `agents_live_run`, `pitch_suite_run`.

## Spend

WT-54 total: $0.0707 (pitch suite) + $0.2233 (live pitch and debate) + $0.2235 (room suite and live suite, one prompt) + $0.3224 (`make eval-agents`) + $0.2188 (both suites again after the review) = **$1.0587** of the $5 budget.

## Known limits and follow-ups

- Release build `20261209T154435Z`: a full refresh run after disk space was freed (SEC bulk files of 2026-12-09, prices to the 2026-12-08 close). The fill, NAV and demo screens above were made on `20261209T101718Z`, a prices-only refresh of `20261208T171702Z`, made after the scheduled 09:15 refresh ran out of disk space. Both builds have the same prices to the 2026-12-08 close.
- The pitch's revenue bars are sourced as "Revenue (TTM), fiscal year to …": a fiscal-year figure under a TTM label.
- The debate response names no order, fill session or build; the page states the fill rule in words. A `CONTRACT:` change would add them.
- Written pitch sections are made by `glint pitch`, not the API (a job would change the endpoint's response); a section without words doesn't store why.
- `useDebate` in `web/src/lib/api/hooks.ts` still polls; the room page uses its own stream hook.
- The autonomy gate (WT-35) can't open before 2027-03-07.

# Glint v0.2.0 release notes

Milestone M7 (PLAN.md §6): research, pitches and the call reader, on the Lamplight interface.
Glint stays a fundamentals-first screener of SEC filings (tier 1) and end-of-day prices (labelled
tier 2). v0.2.0 adds what comes after a screen: a sourced report on one company, a valuation you
can move, a pitch deck, fictional earnings calls read for stress, and a paper fund with an agent
room. Paper money only. Educational tool, not investment advice.

Release build: `20261205T221429Z` (fundamentals as of 2026-12-04 04:52 UTC, prices to the
2026-12-03 close). Checked on a copy of the user database; the real `data/user.sqlite` was not
written by the release checks (WT-52.md).

## M7 criteria

| Criterion (PLAN.md §6) | Evidence | Status |
|---|---|---|
| Save screens | Saved screens with run history and diffs, watchlists, export/import, `glint user backup` (WT-12 #100, WT-51 #138, #141); `/saved` and `/library` load clean on the real build at 1440 and 390 (`e2e/real/pages.spec.ts`); `saved.spec.ts`, `keyboard.spec.ts` in mock mode | ✅ |
| Open a company and get a sourced report | `glint research` / "Make the plain report": every figure a claim with its source (filing accession, price or calculation), sections cite claims by id (WT-29 #116, WT-45 #130). Real build: AAPL's plain report, 106 claims in 8 sections from 3 filings; `glint smoke` checks every section's claims resolve to the report's build and its listed filings. Revenue, operating income, net income and market cap hand-checked against 10-K 0000320193-26-000026 and the 2026-12-03 close (WT-52.md) | ✅ |
| Drag the DCF | DCF sliders on the report; the server computes every value, the UI only moves assumptions inside config ranges (WT-25 #111, WT-53 #144). Real build: ADBE's default case read through the real API (WT-53.md, real-build run); n/m cases (FCF ≤ 0, banks and insurers, foreign price basis) disable the sliders and say why | ✅ |
| Export a pitch deck | `glint pitch TICKER --pptx`, "Download PowerPoint" and print to 16:9 pages (WT-32 + WT-47 #137, #141). Real build: AAPL long, 8 slides, each figure a claim of its report, sized at 15.0% by the mandate's limit checker. A plain pitch has figures and sizing but no prose: "What would change our mind" has no figures until the model layer writes it (WT-54) | ✅ (plain pitch) |
| Read fictional calls with the stress highlights | 12 fictional companies × 8 calls, labelled fictional everywhere (principle 13; WT-28 #114); the stress read and the question classifier's labels with verbatim evidence (WT-30 #119); the call reader (WT-46 #128). Real build: 96 calls, the first with 7 questions labelled and 24 evidence spans (`glint smoke`) | ✅ |

## What's new since v0.1.0

- **Research:** a sourced report per company (WT-29), the annual report's text as sections and
  verbatim excerpts (WT-24, WT-45), comps, DCF and reverse DCF from the build (WT-25), DCF sliders
  and "Generate report" with the cost shown before anything is spent (WT-53).
- **Pitches:** a plain long or short pitch from a report, a PowerPoint deck and a print layout
  (WT-32, WT-47).
- **Calls:** fictional transcripts with a seeded generator, a model-free stress read, and a
  question classifier that says answered, partly answered or deflected with a quote (WT-28, WT-30,
  WT-46).
- **Paper fund and agent room:** a paper broker, hash-chained ledger, NAV against SPY, risk and the
  drawdown brake (WT-26); the written mandate and the pure function that enforces it (WT-22); an
  analyst, risk manager and portfolio manager who debate a trade the limit checker sizes, and you
  decide (WT-33, WT-48). Without a model the room is empty (below).
- **One gateway for every model call:** grounding, budget, metering, cache and replay (WT-21).
  Any number in a model's prose must be in its inputs, or the answer is replaced by the plain view.
- **Your work:** saved screens, run history and diffs, watchlists, export and import, backup, in
  `data/user.sqlite`, which pipeline rebuilds never touch (WT-12, WT-51).
- **Lamplight interface:** Home, the screener on the forest floor, company detail with price panes
  against SPY, the report, the annual report, the call reader, the pitch canvas, the fund, the agent
  room, the Lab's labelled replays, Library and Settings (WT-40 to WT-51, design in
  `docs/design/HANDOFF.md`).
- **Data:** prices in every build (WT-20); sector review, plausibility bounds and display names
  (WT-19); EBIT fallback and convertible notes as debt where they are the only debt (#106, #107).
- **Checked on real data (WT-52):** claim labels in words, the "mixed" basis spelled out, flag
  evidence named with its unit and the reporting currency, New York dates, preset names that
  describe rather than judge, the Fund page's photo, and `glint smoke` over the new pages.

## The numbers

- **Universe** (build `20261205T221429Z`): 7,956 companies with a ticker; default universe 5,204
  (4,117 domestic, 1,087 foreign; 98 Up-Cs). Left out: not on a default exchange 1,937, not an
  operating company 706, no XBRL facts 109. By kind across all 7,956: operating 7,163, fund 433,
  SPAC 336, no listed common stock 24.
- **Coverage** (core mean of 20 line items, default universe, `glint financials --coverage`):
  domestic non-financial **84.1%** at TTM/MRQ (83.8% at v0.1.0) and 84.9% at the latest FY;
  financial 59.4%; foreign 82.3%. Still under the 90% target (SPEC §1.7: recorded, not hidden).
- **P0 null rates, domestic non-financials** (n = 3,407, `glint audit`): enterprise value 39.9%
  (42.7% at v0.1.0), net debt 37.8%, debt/equity 45.0%, ROIC 62.1%, interest coverage 47.2%, P/E
  50.7% (mostly losses), gross margin 38.1%, market cap 1.4%, price 0.3%.
- **Latency** (`glint smoke --perf`, real build, other sessions loading the machine): screen with
  10 filters and near misses p50 82.6 ms, **p95 134.4 ms** (budget 300); company p95 18.7 ms
  (budget 150).

## Verification

- `make check`: engine 2,592 passed (10 skipped), web 750 passed (rebased on WT-53; CI green on
  #145).
- `glint smoke --perf` on the release build: **52/52** (presets, Appendix D companies, search, the
  research, pitch, fund, agent-room and calls pages, two timings).
- Every route on the release build at 1440 and 390: no failed API call, console or page error,
  serious or critical axe violation, or sideways scroll (`npx playwright test -c e2e/real pages`,
  51 passed).
- `make e2e` (mock mode, on a machine loaded by other sessions): 301 of 341 passed in the full run.
  Of the 40 failures (mostly timeouts), 39 passed on a one-worker rerun. The last,
  `detail.spec.ts:14`, is a race in the test: it can click a row before the preset's results
  arrive. It passed 5 of 5 when repeated.
- Hand-checked: AAPL's revenue ($478,834M), operating income ($158,063M), net income ($132,175M)
  against its 10-K, market cap $5.04T against the cover's 14,532,182,000 shares × $346.85, and the
  SPY and AAPL closes against the raw price file (WT-52.md).
- Review: WT-52's separate read-only reviewer (§8.8) found 2 scope slips, 3 display bugs and
  missing tests; all fixed in #145 ("WT-52: review fixes"). Each merged worktree's own review is in
  its decisions file.

## Known limits

See `docs/known-limits.md`. The ones a v0.2.0 user meets first:

- **No model, no prose.** Without an API key the report is the plain view (every figure and its
  source, no narrative), a pitch has figures and sizing but no written sections, and the agent room
  has no debates. The live model layer is WT-54.
- **The annual-report page needs `glint text TICKER` first** for a company whose 10-K hasn't been
  fetched; the page never downloads.
- **The calls' question labels come from a paid run** (`glint calls eval`, about $0.07), and the
  calls are fictional, about fictional companies, labelled wherever they appear.
- **Data findings from the real build, reported to their owners and not fixed in the UI**: JLHL's
  margins above 10,000%, UNL's revenue growth of −508.8%, PARA's $13.2K market cap, comps claims
  stamped with the fundamentals' date, AAPL's customer-share claims read from a receivables passage
  (WT-52.md findings 12–16).

## Decisions recorded for this release

- The Nexus idea-generation session that v0.1.0 deferred is dropped (Ishar, 2026-12-07).
- The Assay light theme is kept for later; nothing is built for it (Ishar, 2026-12-07).

---

# Glint v0.1.0 release notes (tagged 2026-11-26)

Fundamentals-first US stock screener: SEC XBRL filings (tier 1), end-of-day prices (labelled
tier 2), every metric with its formula, inputs, period basis and unit. Educational tool, not
investment advice.

Release build: `20261124T170400Z`. SEC bulk files are of 2026-11-24 and prices run to 2026-11-23,
the last completed session. The build is a `--no-download` rebuild on main with #84–#88, after
the full refresh `20261124T152302Z` (same raw data); both are reported in `data/reports/`. Main
also has #89, merged after the build: the universe panel names the stale-report window from
`/api/meta` ("in the last 15 months"). It changes wording only, not numbers.

## §1.7 success criteria

| Criterion | Evidence | Status |
|---|---|---|
| One command (`glint refresh`) rebuilds everything; if it fails, the previous build stays live | Full refresh `20261124T152302Z`: every stage ok, 651 s; release build `20261124T170400Z` (no download): every stage ok, 429 s, no warnings; build-then-swap with an atomic pointer (`pipeline/swap.py`, `tests/pipeline/test_runner.py`), kill test (WT-07) | ✅ |
| Universe built, real counts by exchange, sector and kind recorded | `glint universe --summary` on the release build, below | ✅ |
| Every P0 metric live and shows its definition | 52 of 52 P0 metrics `live` (71 in the registry, all with definition, inputs, basis, unit); `docs/metrics.md`; shown in the picker, column ⓘ and /metrics. The UI shows Glint's line items, not XBRL tags (known-limits) | ✅ |
| Core-metric coverage ≥ 90% (non-financial US-GAAP 10-K filers, last 15 months); real figure recorded | `glint financials --coverage`, default universe domestic non-financials (n = 3,415; the default universe already leaves out annual reports older than 15 months): **83.8%** at TTM/MRQ, 84.6% at the latest FY (83.6% on 2026-10-30; the same on the 2026-11-23 build). Gaps by reason: MISSING_INPUT 14,333, INSUFFICIENT_HISTORY 3,647, NOT_APPLICABLE_SECTOR 2,822 | ❌ below target; recorded, and v0.1.0 ships with it (user decision 2026-11-23: the spec calls this "a target to measure; the real figure gets recorded"); raising it is v1 work |
| `POST /api/screen` p95 < 300 ms, full universe, 10 filters | `glint smoke --perf` on the release build: p50 55.8 ms, **p95 69.3 ms**, 40 runs, 10 filters with near misses (company page p95 13.0 ms, budget 150). Measured with other sessions loading the machine; 53.7 ms on the 2026-11-23 build | ✅ |
| 30 golden values hand-checked against filings, passing in tests | `engine/tests/golden/golden_values.csv`, `tests/golden/test_golden_filings.py`: **30 of 30** filled and passing (10 companies × revenue, net income, total assets: MSFT, JPM, MU, SBUX, O, KHC, GOOGL, RIVN, BRK.B, TSM), each equal to Glint's value. How they were read, as `verified_by` records it: all 30 read from the filing by Claude (claude.ai) and confirmed by the user ("claude-chat, confirmed by Ishar"), not read by the user alone; the four older rows no person had checked (WAT, AVEX, DUOL, POWI) were rechecked the same way. The CSV's 70 rows: 36 verified by the user, 34 by claude-chat with the user's confirmation; `lookup --pending` and `--recheck` list nothing | ✅ (with the reading method stated) |
| 12 presets working, each with its definition and source | `glint smoke --perf` 45/45 on the release build (43 smoke checks plus 2 timing checks; every preset runs); each preset JSON has `summary`, `how_to_read`, `source` | ✅ |
| Every null in the snapshot has a reason code (enforced by a test) | `tests/metrics/test_stage.py::test_every_null_has_exactly_one_reason` (fixture build); release build checked directly: 309,816 null cells across 71 metrics, **0** without a reason code, 0 with two, 0 with only an info note. Not enforced at build time (known-limits) | ✅ |
| Used for one real Nexus idea-generation session; what was missing logged | Deferred for the 27 Nov internship submission; to be run with Nexus members after. Until then the v1 priority list below is built from `docs/known-limits.md` (user decision 2026-11-26) | ⏸ deferred to v0.1.1 |

## The numbers

- **Universe:** 7,988 companies with a ticker; default universe 5,218 (4,130 domestic, 1,088
  foreign). Left out: not on a default exchange 1,958, not an operating company 703, no XBRL
  facts 109. By kind across all 7,988: operating 7,199, fund 429, SPAC 336, no listed common
  stock 24. Exchanges include TXSE (10, all in the default universe). Up-Cs in the default
  universe: 99 (67 more on the review list, `glint universe --up-c-candidates`).
- **Coverage (core mean of 20 line items, default universe):** domestic non-financial 83.8%
  (TTM/MRQ) / 84.6% (FY); financial 59.1% / 59.8%; foreign 82.1% / 81.8%. Lowest domestic
  items at TTM/MRQ: inventory 54.8%, cost of revenue 61.2%, total debt 61.7%, receivables 64.8%,
  capex 73.0% (inventory and receivables are absent for many service businesses).
- **P0 null rates, domestic non-financials (n = 3,415):** enterprise value 42.7% (48.0% on
  2026-10-31), net debt 40.7%, debt/equity 47.5%, ROIC 65.8%, interest coverage 50.7%, P/E 50.8%
  (mostly NEGATIVE_DENOMINATOR, losses), gross margin 38.0%, market cap 1.2%, price 0.1%.
- **Refresh timings:** full refresh 651 s (download_sec 196 s, extract_facts 187 s, financials
  221 s, companies 34 s, metrics 10 s); `--no-download` rebuild 429 s (it re-extracted facts for #88's new tags). The 2026-11-23 build took
  2,743 s, nearly all the one-off re-fetch of every cover page and the older 10-Ks after #55.
- **Screen latency:** p95 69.3 ms (budget 300 ms); company page p95 13.0 ms (budget 150 ms).
- **Changes since the 2026-11-23 build:** sector overrides (MELI, EBAY, ETSY to Consumer
  Discretionary; NUTX to Health Care; PYPL to Technology; #79, #86); Strive and Great Elm priced
  at their common stock (#84: ASST $7.76B → $1.31B at the time; #87: GEG $765M → $64M);
  share-count history ends at the headline count (#85: last point equals the headline for all
  4,788 companies with one); IFRS bonds as non-current debt where borrowings aren't tagged, and
  TSMC's bonds and current financial assets summed from its 20-F (#88: TSM ROIC FY2024 51.3% →
  39.1%; snapshot metrics changed for 15 companies, all IFRS filers).

## Verification

- Golden values: 30 filing values (10 companies × revenue, net income, total assets) plus the
  earlier hand-checked rows, all passing (see §1.7 for how each was read); 20 metric spot-checks (`tests/golden/spot_checks.csv`), **all 20 agree** with Glint to rounding
  (`tests/golden/test_spot_checks.py`). They were recomputed in code by Claude (claude.ai) from the
  inputs and components Glint lists, and confirmed by the user. That checks formulas and
  definitions; the inputs that are also golden rows were read from the filings. The questions they
  raised led to #88 (IFRS bonds and short-term investments; TSM ROIC 51.3% → 39.1%; FY-history
  wording) and to two known limits (restricted cash; 58 IFRS bond filers).
- Full review against SPEC §1.5 and §1.7 (a separate read-only reviewer, given the code and the SPEC):
  no P0. Fixed before v0.1.0 in #72: late-filer and fiscal-year-change rules now read
  `config/thresholds.yaml` (they had been hard-coded), and flag questions are built from their own
  thresholds, with one stale-filing number (principle 8). Deferred to v1, listed in
  `docs/known-limits.md`: accounting standard not shown, XBRL tags not in the UI, universe
  defaults in code, excluded shown as a total, null-reason rule enforced only in tests, verdict-like
  preset wording (WT-11.md 2026-11-23).

## Known limits

See `docs/known-limits.md`.

## v1 priority list

Built from `docs/known-limits.md`, not from real use: the Nexus session is deferred to v0.1.1 and
will reorder this list. Ordered by impact: how many companies a limit touches and how far it moves
a number.

1. **Restricted cash noted on the cell.** 604 default-universe companies (SBUX among them) tag only
   cash including restricted cash, so their net debt, EV and cash/market cap count it with no
   note. Show the note `concepts.yaml` already asks for.
2. **A freshness limit on share-count change.** `share_count_change_yoy` uses the latest diluted
   count however old it is: about 170 companies use a count more than a year older than their TTM
   end (REG's is from 2020).
3. **IFRS bonds for the 58 filers.** Debt may be understated for 58 default-universe IFRS filers
   that tagged bonds or notes since 2025: NMG and HITI, where bonds exceed borrowings; NAK, TURB,
   SPRC, NXE, QUCY, LCFY and the banks, which tag no borrowings. Each needs its own balance-sheet
   check, as TSMC had in #88.
4. **CHS and NRUC priced at a non-common listing.** Neither has a common listing, and Glint
   prices a company at its most liquid SEC ticker, which for them is a preferred or note. Detecting these symbols from the
   cover needs a new companies.parquet column (a contract change); ASST and GEG were fixed by hand
   (#84, #87).
5. **GOOGL D&A is depreciation only.** GOOGL tags no amortization line, so its D&A, and with it
   EBITDA and net debt/EBITDA, leave amortization out (spot-check SC14, `tests/golden/spot_checks.csv`).
   Check which other filers do the same.
6. **Shift-click secondary sort.** The API supports `sort.then` (#80); the UI isn't wired to it
   yet. This is a convenience, and it changes no number.
