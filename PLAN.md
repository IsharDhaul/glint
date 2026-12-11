# Glint plan: from screener to paper fund

Agreed on 2 Dec 2026. This is the working plan for everything after v0.1.0. The plain-language version is `PLAN-SIMPLE.md`. The thinking behind it, with diagrams and clickable mockups, is in `explore/index.html`; that page explains, and this file decides.

## 0. How to use this plan

- **Order, not dates.** Work is grouped into waves 5–10 (continuing `docs/worktrees/README.md` §8.3). Each worktree has a "Done when" list. Nothing here has a deadline.
- **WT-18 turns this plan into briefs.** It writes one brief per worktree in `docs/worktrees/`, in the Part 9 shape. From then on the brief is the working document for its worktree. A worktree that changes its own scope updates its own section of this file in the same PR.
- **The existing rules still apply:** `CLAUDE.md`, the golden rules (§8.2), contract changes (§8.6), the lifecycle checklist (§8.7) and the review protocol (§8.8). At most three active worktrees.
- **Repos.** All work happens in `IsharDhaul/glint` (this checkout). `IsharDhaul/glintv0.1.0` is the frozen internship snapshot: nothing is ever pushed to it.
- **Numbering.** New worktrees are WT-18 to WT-35. WT-16 (foreign filers) and WT-17 (restatements) stay reserved as the Wave 4 note says. WT-12 keeps its number with a new scope. WT-13, WT-14 and WT-15 move to §9.

## 1. What we're building

Glint becomes a hedge fund in a box that only ever uses paper money. The screener stays the top of the funnel:

```
screen ─▶ research report ─▶ pitch ─▶ agent debate ─▶ paper position ─▶ outcome review
   ▲                                                                        │
   └──────────────────── what worked feeds the next decision ◀──────────────┘
```

AI agents (an analyst, a risk manager and a portfolio manager) research, pitch and argue about trades for a fictional $1,000,000 fund. A written mandate with hard limits governs them, and code enforces it. Every decision is logged with who proposed it, why, what risk said and how it turned out. An earnings-call stress reader is built and tested on fictional transcripts. A trading algorithm and real money are far-future: this plan only leaves room for them (§9).

## 2. Decisions

Agreed with Ishar on 2 Dec 2026:

| # | Decision |
|---|---|
| D1 | Build on `IsharDhaul/glint`. Keep `glintv0.1.0` frozen. |
| D2 | Taproot's ideas move into Glint, not its code: the grounding check, filing-text extraction, one digest feeding every export. |
| D3 | Research asks questions; the fund makes calls. Research pages and flags stay verdict-free. Agents may decide, but only for the paper fund, inside the mandate, with every decision logged. Principle 5 is rewritten (§3). |
| D4 | Every user-owned row has an `owner_id` from day one. One local owner, no login until Glint is shared. |
| D5 | Fund v1 holds long positions and cash. Pitches may be long or short. Shorts reach the fund in a later version, with a stated borrow-cost assumption, because borrow data isn't available. |
| D6 | US SEC filers only. End-of-day prices. Orders fill at the next session's close. |
| D7 | Hard limits are code. The model writes prose and picks assumptions and sizes within configured ranges; code computes every number and enforces every limit. |
| D8 | Autonomous mode is earned: it can be switched on only after at least 90 days of human-approved decisions and at least 20 decisions with a 30-day review. A −15% drawdown switches the fund back to human mode. |
| D9 | No transcript purchase. The stress detector is built and tested on fictional transcripts about fictional companies. It's a reading aid; agents don't see a stress score until a study on real transcripts says it predicts something. |
| D10 | Claude API. $100 a month hard cap (set in the Anthropic Console and enforced in code; $50 until 11 Dec 2026). Tests replay recorded answers and cost nothing. |
| D11 | Forest and sand stay. Night (dark) is the default theme; Assay (light) is the other. The front end is rebuilt inside `web/`; the plumbing stays. **Amended 6 Dec 2026:** the design source of truth is `docs/design/HANDOFF.md` (Night tokens on a forest-green ground, one forest photograph per page; Assay undecided). Where they disagree, HANDOFF.md wins. |
| D12 | Charts: Lightweight Charts for time series (with TradingView's attribution), visx for custom marks. Recharts goes once nothing uses it. |
| D13 | A pitch deck is an export of the research digest (PPTX, plus a print layout for PDF), so deck and report can't disagree. |
| D14 | A paid, multi-user Glint is possible if it goes public. Design for it now (owner ids, per-owner LLM metering, a swappable price provider). Build none of it now. Showing price data to other people needs a business data licence. |
| D15 | Real money: a checklist only (§9.4). |

New in this plan (engineering calls; change any of them through the decisions log):

| # | Decision | Why |
|---|---|---|
| D16 | User data moves from `user.duckdb` (SPEC §4.7) to `data/user.sqlite` in WAL mode. | The API and the scheduled fund run both write. DuckDB lets one process open a file for writing and locks everyone else out; SQLite handles small writes from two processes, and its schema maps onto Postgres if Glint goes multi-user. Builds stay DuckDB. |
| D17 | Builds carry daily bars and splits (`prices_daily`, `price_splits`). `DB_SCHEMA_VERSION` 4 → 5. | Charts, comparisons and NAV then read the same build as every other number, and every response keeps one `build_id`. |
| D18 | Fund prices are price return only, for the fund and for SPY, and labelled as such. | No dividend data yet. Comparing like with like beats a half-adjusted benchmark. |
| D19 | The Wave 4 rule ("use v0.1 for 2 weeks first") is replaced by this plan. | v0.1.0 was tagged on 26 Nov and the direction is now set. |
| D20 | The screener moves to `/screener`; `/` becomes the dashboard; old links with `s=`, `t=`, `d=` or `c=` redirect. **Amended 6 Dec 2026 (`docs/design/HANDOFF.md` §3):** `/` becomes Home (WT-42), not the dashboard; the fund lives at `/fund`. `/company/[ticker]` redirects to `/research/[ticker]` (or `/screener/[ticker]` with a screen parameter) and `/room` to `/fund/room` (WT-41). Round 0 moved the screener and its redirects. | The dashboard is the home of a fund. Shared v0.1 links must keep working. |
| D21 | The agent room shows a turn only after it passes grounding. No token-by-token streaming. | Text that might fail the check must never reach the screen. |
| D22 | Per-run LLM cap of $1.00 on top of the monthly cap. | One runaway loop can't spend a month's budget. |

## 3. Principles: changes to CLAUDE.md and SPEC §1.5

Principles 1–4 and 6–9 stay word for word. Principle 9's "saved screens or watchlists" becomes "anything in the user database". Replace 5 and add 10–14:

5. **Research asks questions; the fund makes calls.** Flags, research pages and reports describe and ask, with the evidence attached. Only the paper fund's agents decide, inside a written mandate, and every decision is logged with its reasons and its outcome.
10. **Code computes; the model writes.** Every number comes from a filing, a price or a calculation in code. A model writes prose, and it chooses assumptions, sizes and conviction within ranges set in config. Those choices are labelled as choices, never shown as facts. Any number in a model's prose must appear in its inputs or in its own structured answer. Otherwise the answer is retried once and then replaced by the plain view.
11. **Limits are code.** The mandate is enforced by a pure function, at proposal time and again at decision time. No agent, prompt or setting overrides it.
12. **The ledger is append-only.** Fund records are never updated or deleted; corrections are new rows. Every decision stores the agent, model, prompt version, inputs (build id, accessions) and grounding result.
13. **Fiction is labelled and stays fictional.** Fictional transcripts are about fictional companies, are labelled wherever they appear, and can never be attached to a real company. Illustrative content anywhere in the UI is labelled.
14. **Paper only.** Nothing in Glint can move real money. A broker other than the paper broker needs the real-money gate in §9.4.

## 4. Architecture

### 4.1 New modules

| Package | Job | Built in |
|---|---|---|
| `engine/glint/user/` | User database: connection, migrations, owners, saved screens, watchlists, layouts, backup | WT-18, WT-12 |
| `engine/glint/llm/` | The only path to a model: client, prompts, grounding, budget, metering, cache, formatter | WT-21 |
| `engine/glint/jobs/` | Background jobs for anything that waits on a model | WT-21 |
| `engine/glint/filingtext/` | 10-K/10-Q/20-F/40-F text: sections, excerpts with offsets | WT-24 |
| `engine/glint/valuation/` | Comps, DCF, reverse DCF | WT-25 |
| `engine/glint/research/` | Digest, claims, report, narrative | WT-29 |
| `engine/glint/calls/` | Transcript model, fictional generator, stress features, classifier | WT-28, WT-30 |
| `engine/glint/pitch/` | Pitch content and exports | WT-32 |
| `engine/glint/fund/` | Mandate, limits, clock, paper broker, ledger, NAV, risk, reviews | WT-22, WT-26 |
| `engine/glint/agents/` | Roles, prompts, debate protocol, runner, autonomy gate | WT-33, WT-35 |

### 4.2 Data flow

```
SEC bulk files ─┐
daily prices ───┴─▶ glint refresh ─▶ build (DuckDB) ─┬─▶ screener ─▶ candidates
                                                     ├─▶ valuation (code)
SEC filing text ─▶ filing text (code) ───────────────┴──────────────────┐
                                                                         ▼
                                                     digest + claims ─▶ research report ─▶ pitch
                                                                         │
digest + book + limit results (code) ─▶ agents (model, grounded) ─▶ limit checker (code)
     ─▶ decision (you, or autonomous later) ─▶ paper broker ─▶ ledger ─▶ NAV, risk, reviews

fictional transcripts ─▶ stress features (code) + classifier (fast model) ─▶ stress read (reading aid only)
```

### 4.3 Storage

| Store | Holds | Changed by |
|---|---|---|
| `data/builds/*.duckdb` | Everything v0.1 holds, plus `prices_daily` and `price_splits` (D17) | Every refresh; build-then-swap as today |
| `data/user.sqlite` | Everything you or the agents create (§4.4) | Never by a refresh. Forward-only migrations. `glint user backup` |
| `~/GlintData/raw/` | SEC bulk files, prices, snapshots, plus `sec-text/` and `calls/` (new) | Ingest commands, filing-text fetches, the transcript generator |
| `~/GlintData/llm-cache/` | Model answers keyed by model, prompt version and inputs | The LLM gateway. Safe to delete; refilling costs money |

Point-in-time is half there already. `financials` keeps `filed`, `first_filed_value` and `first_filed_date` for every line item. Snapshots have been archived since 30 Oct (three dates so far). WT-14 builds on both (§9.2).

### 4.4 User database (`user.sqlite`, `USER_SCHEMA_VERSION = 1`)

Every table has `owner_id NOT NULL` except `owners` and `schema_migrations`. Tables marked **insert-only** have SQLite triggers that reject UPDATE and DELETE.

| Table | Holds | Written by |
|---|---|---|
| `owners`, `schema_migrations` | The local owner; applied migrations | WT-18 |
| `saved_screens`, `screen_runs`, `watchlists`, `watchlist_items`, `layouts` | SPEC §4.7's user tables, plus dashboard layouts | WT-12 |
| `llm_calls` | Purpose, model, prompt name and version, tokens, cost, cache hit, grounded, attempts, latency, what it was for | WT-21 |
| `jobs` | Kind, status, reference, error, timestamps | WT-21 |
| `research_reports` (insert-only) | Ticker, CIK, build id, accessions, prompt version, digest, narrative, grounding result | WT-29 |
| `claims` (insert-only) | One per figure in a report: value, unit, metric or line item, period, accession, filed date, build id | WT-29 |
| `valuations` | Ticker, build id, comps or DCF, assumptions, result, who set the assumptions | WT-25 |
| `stress_reads` | Call id, detector version, features, evidence spans | WT-28, WT-30 |
| `pitches` | Report, direction, content, sizing | WT-32 |
| `funds` | Name, inception, starting capital | WT-26 |
| `mandates` (insert-only) | Fund, version, limits | WT-22 |
| `proposals` (insert-only) | Fund, ticker, action, size, report, pitch | WT-33 |
| `agent_turns` (insert-only) | Proposal, order, agent, model, prompt version, inputs, output, grounded | WT-33 |
| `limit_checks` (insert-only) | Proposal, stage, mandate version, inputs, results, largest passing size | WT-22, WT-33 |
| `decisions` (insert-only) | Proposal, mode, actor, outcome, size, reason, exit triggers | WT-33 |
| `orders`, `fills` (insert-only) | Ticker, side, quantity, session, price | WT-26 |
| `nav_snapshots` (insert-only) | Session, cash, positions value, NAV, SPY close, drawdown | WT-26 |
| `outcome_reviews` (insert-only) | Decision, horizon, return, SPY return, exit triggers that fired | WT-26 |
| `ledger_events` (insert-only) | Every fund event in order, with the hash of the event before it | WT-26 |

State that changes (a proposal's status, the fund's mode, positions, cash) is derived from events, not stored and edited. A worktree that needs a new column or table adds a numbered migration through the contract protocol (§8.6).

### 4.5 The model layer

- **One gateway.** Only `engine/glint/llm/` imports the Anthropic SDK, the same rule as `core/http.py` for SEC and `PriceProvider` for prices.
- **Two model roles.** Reasoning: `GLINT_LLM_MODEL`, default `claude-sonnet-5-5`. Classification: `GLINT_LLM_FAST_MODEL`, default `claude-haiku-5-5`.
- **Three surfaces.** Research (reports): verdict phrases rejected. Fund (pitches, agent turns): verdicts allowed. Tool (natural-language screens, later): no company numbers sent at all.
- **Grounding on every answer:** schema check; numbers only from inputs or the answer's own structured fields; every ticker resolved through the search index; one retry carrying the reason; then the plain view.
- **Figures written once.** `engine/glint/llm/format.py` formats numbers exactly as `web/src/lib/format.ts` does (a parity test keeps them equal), so the figures a model reads match the page.
- **Budget:** $100 a month ($50 until 11 Dec 2026) and $1.00 per run, both enforced before a call is sent; warn at 80%; prices kept in `config/llm.yaml` with the date they were checked.
- **Prompt caching** for the digest that every debate turn re-reads.
- **Tests replay recordings;** a missing recording fails the test.

### 4.6 Fiction rules (fictional transcripts)

- Fictional companies have ids like `fict-01`, no CIK and no ticker. A test checks every fictional name against the SEC company list.
- The database refuses to attach a fictional call to a CIK.
- Every API response about a fictional call carries `fictional: true`; every screen showing one says "Fictional".
- Real company pages never show a fictional transcript. Their Calls tab says "No transcript source yet."
- Fictional transcripts use the shape a vendor would deliver (participants, prepared remarks, Q&A turns), so real ones later need one adapter and nothing else.

### 4.7 API additions

All new endpoints follow SPEC §5.5's error model and carry `build_id`. WT-18 adds them as 501 stubs.

| Endpoint | Purpose | Built in |
|---|---|---|
| `GET /api/me`, `GET\|PUT /api/me/settings`, `GET\|PUT /api/me/layout` | Owner, theme, dashboard layout | WT-12 |
| `GET /api/usage` | Month-to-date model spend against the budget | WT-21 |
| `GET /api/jobs/{id}` | Status of a background job | WT-21 |
| `GET /api/prices/{ticker}?from=&to=` | Daily bars and splits from the build | WT-20 |
| `GET /api/valuation/{ticker}/comps`, `POST /api/valuation/{ticker}/dcf` | Comps; DCF on given assumptions | WT-25 |
| `GET\|POST /api/research/{ticker}`, `GET /api/research/reports/{id}` | Latest report; generate one (returns a job); a stored version | WT-29 |
| `GET /api/calls`, `GET /api/calls/{id}`, `GET /api/calls/{id}/stress` | Fictional calls and their stress reads | WT-28, WT-30 |
| `POST /api/pitches`, `GET /api/pitches/{id}`, `GET /api/pitches/{id}/deck.pptx` | Pitch from a report; export | WT-32 |
| `GET /api/fund`, `/positions`, `/nav`, `/ledger`; `GET\|PUT /api/fund/mandate`; `POST /api/fund/init` | The paper fund | WT-26 |
| `POST /api/room/proposals`, `GET /api/room/debates[/{id}]`, `GET /api/room/debates/{id}/events` (SSE), `POST /api/room/decisions/{id}`, `PUT /api/room/mode` | The agent room | WT-33, WT-35 |

Existing contracts gain: `companies.display_name`, `NoteCode.EXTREME_VALUE` and `MetricDefinition.coverage` (all WT-18; filled by WT-19).

### 4.8 Config and environment

Principle 8 covers every new threshold. New files, each with a pydantic model and a load test:

| File | Holds |
|---|---|
| `config/llm.yaml` | Model roles, prices per model with the date checked, verdict phrases for research surfaces, retry rule, max tokens per purpose |
| `config/mandate.yaml` | Default mandate: single name 15%, sector 35%, cash floor 5%, order ≤ 1% of 3-month average daily dollar volume, daily turnover 20%, no shorts, stale-price limit, drawdown brake −15%, starting capital $1,000,000, slippage 5 bps, commission 0 |
| `config/valuation.yaml` | DCF defaults and allowed ranges, the minimum gap between discount rate and terminal growth, peer rules |
| `config/stress.yaml` | Features on or off, minimum history (4 calls), `agent_visible: false` |
| `config/agents.yaml` | Max turns, max revisions, max proposals per day, review horizons (30 and 90 days), the autonomy gate (90 days, 20 reviewed decisions) |
| `config/lexicons/*.yaml` | Our own hedging and uncertainty word lists |

New in `.env.example`: `GLINT_LLM_FAST_MODEL`, `GLINT_LLM_MONTHLY_BUDGET_USD=50`, `GLINT_LLM_RUN_BUDGET_USD=1.00`, `GLINT_LLM_CACHE_DIR=~/GlintData/llm-cache`, `GLINT_LLM_MODE=live|record|replay`. `ANTHROPIC_API_KEY` and `GLINT_LLM_MODEL` exist already. `TAPROOT_URL` is retired: research now lives in Glint (F25 dropped). Glint runs without a key: the model sections show the plain view and say why.

### 4.9 Web

> **Amended 6 Dec 2026:** `docs/design/HANDOFF.md` is the design source of truth for WT-40 to WT-51: positioning, tokens and type (§2), shell and routes (§3), the forest photographs (§4), page specs (§5), libraries (§6) and worktrees (§7). Where this section disagrees, HANDOFF.md wins. WT-27, WT-31 and WT-34 are superseded. The tables and rules below are kept as history.

**Routes**

| Route | Page | Built in |
|---|---|---|
| `/` | Dashboard (until then, a redirect to `/screener`) | WT-34 |
| `/screener`, `/saved` | Screener; saved screens and watchlists | WT-27 |
| `/company/[ticker]` | Research page: chart, then Overview, Valuation, Filings, Calls, Sources | WT-27, WT-31 |
| `/calls`, `/calls/[id]` | Fictional calls and the stress reader | WT-31 |
| `/pitches/[id]` | Pitch view and print layout | WT-32 |
| `/fund`, `/room/[id]`, `/settings` | Paper fund and ledger; agent room; theme, mandate, budget | WT-34 |
| `/presets`, `/metrics`, `/about` | Kept, moved onto the new shell | WT-23 |

**Design rules** (the mockups in `explore/mockups/` are the reference):

- Night is the default; Assay is the other theme. Both come from one token set in OKLCH, with contrast tested for both.
- Words in Atkinson Hyperlegible Next. Numbers and dates in IBM Plex Sans with tabular figures (Atkinson's slashed zero makes dates look like code). Plex Mono only for accessions and ids.
- Up is blue, down is vermilion, caution is ochre, purple marks the user's hand. Every value carries a sign and an arrow.
- Motion only answers a change: a count ticks when your edit or a new close changes it, a panel slides when you open it, a fill gets one stamp. Nothing moves on its own. Reduced motion turns all of it off.
- No fake live ticking. Numbers change when a build or a close lands.
- Keyboard first: ⌘K everywhere, j and k in every list, `?` for the shortcut sheet, single-key shortcuts only outside text fields.
- One popover at a time. Every number shows its source on hover or focus.
- Every state designed: skeletons shaped like what's coming, empty states that offer the next action, errors scoped to the failing source, a three-step first run.

**What stays:** URL state, the in-browser snapshot engine and its parity test, the API client and generated types, TanStack Query/Table/Virtual, formatting and units libraries, MSW mocks, Playwright and axe checks.

**Web worktrees in parallel.** WT-23 adds every web dependency the later web worktrees need and registers every route and nav entry as a stub. After that, two web worktrees may run together if they own different paths and neither touches `package.json`.

**Mocks.** A worktree that adds an endpoint extends `glint fixtures synthetic` to write its mock JSON into `web/mocks/`. The web worktree that uses it adds the MSW handler.

## 5. Worktrees

### 5.1 Summary

| WT | Name | Wave | Size | Needs merged first |
|---|---|---|---|---|
| 18 | foundation-v2 | 5 | L | v0.1.0 (tagged 26 Nov) |
| 19 | data-trust | 6 | M | 18 |
| 20 | prices-in-build ★ | 6 | S–M | 18 |
| 12 | saved-screens (rescoped) | 6 | M | 18 |
| 21 | llm-gateway ★ | 6 | M | 18 |
| 22 | mandate-limits | 6 | S | 18 |
| 23 | design-system | 6 | L | 18 |
| 24 | filing-text | 7 | M | 18 |
| 25 | valuation | 7 | M | 18, 19 |
| 26 | fund-core ★ | 7 | L | 20, 22 |
| 27 | screener-company-ui | 7 | L | 12, 19, 20, 23 |
| 28 | fictional-calls | 7 | M | 18 |
| 29 | research ★ | 8 | L | 19, 21, 24, 25 |
| 30 | call-classifier | 8 | M | 21, 28 |
| 31 | research-calls-ui | 8 | M | 27, 29, 30 |
| 32 | pitch | 9 | M | 22, 29 |
| 33 | agent-room ★ | 9 | L | 21, 22, 26, 29 |
| 34 | fund-ui ★ | 9 | L | 23, 26, 33 |
| 35 | autonomous | 10 | M | 33, 34, and the gate (D8) |

Sizes as SPEC Part 6: S is about one session plus review, M is 2–4, L is 5 or more. ★ = critical path. Ports follow §8.5 (`80NN` and `30NN`).

### 5.2 Briefs

#### WT-18 · foundation-v2 (wave 5, L)

**Goal.** Contracts, stubs, the user database, config and docs, so waves 6–10 can run in parallel without editing each other's files. Like WT-00, it builds no features.

**Owns.** `engine/glint/contracts/`, `contracts/`, `engine/glint/cli.py`, `engine/glint/api/app.py`, `engine/glint/user/db.py` and `engine/glint/user/migrations/`, empty packages from §4.1 with their CLI and router stubs, the new config files (skeletons), `.env.example`, `engine/pyproject.toml` and `uv.lock`, `CLAUDE.md`, `docs/SPEC.md`, `docs/worktrees/`, `docs/STATUS.md`, `docs/decisions/WT-18.md`.

**Steps**

1. Put §3 into `CLAUDE.md` and SPEC §1.5. Make the SPEC changes listed in §11.
2. Contracts: pydantic models for every table in §4.4 and every body in §4.7; the Signal, Broker and Clock protocols (§9.1); `NoteCode.EXTREME_VALUE`; `companies.display_name`; `MetricDefinition.coverage`; the `prices_daily` and `price_splits` DDL. One bump: `DB_SCHEMA_VERSION` 4 → 5. Run `make contracts`.
3. User database: `user.sqlite` in WAL mode; numbered forward-only migrations; `USER_SCHEMA_VERSION = 1` creating every table in §4.4 with its insert-only triggers; the local owner created on first run; a `current_owner` dependency for the API.
4. Stubs: CLI sub-apps `user`, `llm`, `text`, `valuation`, `research`, `calls`, `pitch`, `fund`, each command saying which worktree builds it; a router per §4.7 endpoint returning 501 with the worktree's number.
5. Config files with the defaults in §4.8, each with a model and a load test.
6. Engine dependencies added up front: `anthropic`, `python-pptx`, `selectolax`.
7. Docs: the waves 5–10 diagram, ownership rows and rounds in `docs/worktrees/README.md`; a brief for each of WT-19 to WT-35 and revised briefs for WT-12 to WT-15, from §5.2 and §9; STATUS rows.

**Done when**

- [ ] CI is green and `make contracts` leaves no diff.
- [ ] `glint --help` lists every new command, and each says which worktree builds it.
- [ ] Every new endpoint returns 501 naming its worktree.
- [ ] The first API start creates `user.sqlite` with one owner. A test checks that every table except `owners` and `schema_migrations` has `owner_id NOT NULL`.
- [ ] A test shows UPDATE and DELETE fail on every insert-only table.
- [ ] Briefs for WT-19 to WT-35 exist and STATUS lists them.

**Demo.** `glint --help` · `curl -s localhost:8018/api/room/debates` · `sqlite3 data/user.sqlite .tables`

#### WT-19 · data-trust (wave 6, M)

**Goal.** Fix what an agent would build a wrong thesis on, before any agent exists.

**Owns.** These paths belonged to WT-01, WT-04 and WT-06, all merged; no other open worktree edits them while WT-19 is open: `config/sector_overrides.yaml`, plausibility bounds in `config/thresholds.yaml`, `engine/glint/universe/names.py` (new), the EXTREME_VALUE rule in `engine/glint/metrics/`, the messages in `engine/glint/screen/validate.py`, coverage in `engine/glint/quality/`, tests, `docs/decisions/WT-19.md`.

**Steps**

1. Sector review: export the 500 largest companies with SIC, SIC description and Glint sector. Review them by hand, and add an override for each mismatch with a one-line reason citing the company's own 10-K. Start with EXPE and A, both Industrials today.
2. Plausibility: bounds per metric in config (for example ROIC above 100% or below −100%). Values outside get EXTREME_VALUE, shown as the value plus ⓘ "outside the usual range: check the inputs". Values never change.
3. Display names: one server-side cleaner (suffixes such as `INC`, `CORP/`, `/DE`; casing with an exceptions list) fills `companies.display_name`. Search, the palette, reports and agents use it.
4. Coverage: the share of the default universe with a value, per metric, on `/api/metrics`.
5. Screen warnings in the user's terms: filter labels instead of `filters.children.1`, values in the units the UI shows.

**Done when**

- [ ] EXPE and A each have an override, or a decision line saying why not.
- [ ] Every value outside its bounds carries EXTREME_VALUE (whole-snapshot test). EXPE's ROIC of 154.8% on the 24 Nov build is one of them.
- [ ] No search result shows a raw SEC suffix (test over the full name list).
- [ ] No API warning contains `filters.` (test).
- [ ] `glint audit` and `glint smoke` still pass.

#### WT-20 · prices-in-build ★ (wave 6, S–M)

**Goal.** Each build carries daily bars and splits, so the price chart, comparisons and the fund's NAV come from the same build as every other number.

**Owns.** The prices step in `engine/glint/pipeline/` (WT-07's path), `engine/glint/api/routers/prices.py`, synthetic bars through `glint fixtures`, `config/prices.yaml` (the benchmarks list; WT-18 moved it out of `thresholds.yaml`, which WT-19 edits in the same wave), tests, `docs/decisions/WT-20.md`.

**Steps**

1. Copy bars for every primary ticker, plus the benchmarks in `config/prices.yaml` (`benchmarks: [SPY]`), from `~/GlintData/raw/prices/daily/` into `prices_daily`; splits into `price_splits`.
2. `GET /api/prices/{ticker}` returns bars, splits, `as_of` and `build_id`.
3. Synthetic builds include bars, so charts work in mock mode.

**Done when**

- [ ] ADBE and SPY closes in the build equal the raw files for every session (fixture test, plus a spot check on a real build).
- [ ] p95 under 150 ms for a year of bars.
- [ ] Warm refresh time recorded; target under one extra minute.

#### WT-12 · saved-screens, rescoped (wave 6, M)

**Goal.** The original WT-12 brief, on `user.sqlite` with owner ids, plus layouts, settings and backup. No web work: the UI comes in WT-27.

**Owns.** `engine/glint/user/` (it may add migrations to WT-18's), `engine/glint/api/routers/saved.py`, `engine/glint/api/routers/me.py`, tests, `docs/decisions/WT-12.md`.

**Steps.** The original brief's steps 1–6 (CRUD, run history per build, entered and left with the filter responsible, watchlists, JSON import and export), then `/api/me`, settings and layout endpoints, and `glint user backup` (SQLite's backup API, a dated copy in `~/GlintData/backups/`).

**Done when.** The original acceptance boxes, with `user.sqlite` in place of `user.duckdb`. The "a refresh never touches user data" test is written first.

#### WT-21 · llm-gateway ★ (wave 6, M)

**Goal.** One gateway for every model call, with grounding, a budget, metering, a cache and offline tests.

**Owns.** `engine/glint/llm/`, `engine/glint/jobs/`, values in `config/llm.yaml`, `engine/tests/llm/`, `engine/tests/fixtures/llm/`, `docs/decisions/WT-21.md`.

**Steps**

1. Client: `complete(purpose, prompt, inputs, schema, model_role, surface)`. Check the current SDK docs for structured output and prompt caching, and record the approach.
2. Prompts as files with a version in their front matter. The version is part of every cache key and every ledger row.
3. Formatter: `llm/format.py` with a parity test against `web/src/lib/format.ts` over a shared table of values.
4. Grounding, written fresh from Taproot's idea (§4.5).
5. Budget: month-to-date spend from `llm_calls`; an estimate before each call; refusal at the monthly or per-run cap; a warning at 80%.
6. Metering: one `llm_calls` row per call.
7. Cache: JSON files in `GLINT_LLM_CACHE_DIR`, written atomically.
8. Modes: `replay` (the test default; a missing recording fails), `record` (manual: `glint llm record <suite>`, costs money), `live`.
9. Jobs: a small in-process runner, the `jobs` table and `GET /api/jobs/{id}`.
10. `glint llm usage` and `GET /api/usage`.

**Done when**

- [ ] Engine tests pass with sockets blocked.
- [ ] Answers with an invented number, an invented ticker or (on a research surface) "undervalued" are each rejected, retried once, then replaced by the plain view.
- [ ] With $50 already spent this month, a call is refused before it's sent.
- [ ] Every call writes exactly one `llm_calls` row; a cache hit records $0.
- [ ] The Python and TypeScript formatters agree on the shared table.

#### WT-22 · mandate-limits (wave 6, S)

**Goal.** The written mandate and the pure function that enforces it.

**Owns.** `engine/glint/fund/mandate.py`, `engine/glint/fund/limits.py`, values in `config/mandate.yaml`, `engine/tests/fund/test_limits*.py`, `docs/decisions/WT-22.md`.

**Steps**

1. The mandate comes from config and is versioned per fund. A change is a new version.
2. `check(book, proposal, prices, mandate, stage)` returns one result per limit (value, threshold, pass, a sentence for the UI) and the largest size that passes all of them.
3. Limits: single name, sector, cash floor, order size against average daily dollar volume, daily turnover, no shorts, no trading on stale prices, no new positions while the drawdown brake is on.

**Done when**

- [ ] Property tests: for random books and proposals, an order filled at the checked size never breaks a limit, and the reported maximum is the largest passing size to 0.01 percentage points.
- [ ] Each result reads as a sentence: "Technology would be 37.7% against a 35% limit."

#### WT-23 · design-system (wave 6, L; the first web worktree)

**Goal.** Night and Assay tokens, the app shell, the component kit and chart wrappers. Today's pages move onto the shell with their behaviour unchanged.

**Owns.** `web/src/app/layout.tsx`, `web/src/app/globals.css`, `web/src/components/{ui,layout,charts}/`, `web/src/lib/tokens*`, stub pages for every new route, restyling (no behaviour change) of the existing pages it moves onto the shell, `web/package.json` and its lockfile, `docs/DESIGN.md`, `docs/design-direction.md`, `docs/decisions/WT-23.md`.

**Steps**

1. Tokens for both themes, taken from the mockups; `tokens.test.ts` checks both.
2. Type as in §4.9.
3. Shell: top band with ⌘K, left rail (Dashboard, Screener, Research, Calls, Pitches, Fund, Agent room), as-of line, stub pages naming their worktree.
4. Kit: panel, table styles, tabs, single popover, ticker hover preview, skeleton, empty and error states, Real / Illustrative / Fictional labels, count tick, reduced-motion handling.
5. Charts: a price chart on Lightweight Charts with the attribution logo on; visx sieve, histogram, percentile tick, meter and sparkline; a drag-to-rearrange grid on dnd-kit.
6. Every web dependency the later web worktrees need.

**Done when**

- [ ] axe finds nothing on any page, in both themes, at 1440 and 390 wide.
- [ ] Contrast tests pass for both themes.
- [ ] Existing unit and Playwright tests pass with URLs unchanged.
- [ ] The kitchen-sink page shows every component in both themes.

#### WT-24 · filing-text (wave 7, M)

**Goal.** Read 10-K, 10-Q, 20-F and 40-F text into sections and excerpts with offsets, through the SEC gateway.

**Owns.** `engine/glint/filingtext/`, trimmed filing fixtures (added through `glint fixtures`), tests, `docs/decisions/WT-24.md`.

**Steps**

1. Find the primary document from the submissions index; fetch it through `core/http.py`; cache under `~/GlintData/raw/sec-text/<cik>/<accession>/`.
2. HTML to blocks, then Item sections: the longest occurrence beats the table of contents; a 20-F's Item 4.A folds into 4; with no Item headings, split by headings; a 40-F reads its EX-99 exhibits.
3. Extract the business one-liner (verbatim), risk-factor headings, customers at 10% or more, dated expiries, and keyword counts without known boilerplate.
4. The cache key carries an extractor version. CLI: `glint text AAPL`.

**Done when**

- [ ] Fixture tests pass for a 10-K (AAPL), an integrated 20-F (ASML), a 20-F with Items (TSM) and a 40-F.
- [ ] Every excerpt carries accession, section and character offsets, and the text at those offsets matches (test).
- [ ] No network outside `core/http.py` (test).

#### WT-25 · valuation (wave 7, M)

**Goal.** Comps and a simple DCF in code, with assumptions that a person or an agent sets inside configured ranges.

**Owns.** `engine/glint/valuation/`, `engine/glint/api/routers/valuation.py`, values in `config/valuation.yaml`, tests, golden DCF rows, `docs/decisions/WT-25.md`.

**Steps**

1. Inputs straight from the build: TTM free cash flow, diluted shares on the build's share basis, net debt with its notes, price.
2. Comps: peers in the same Glint sector and SIC group within a size band. Below the minimum peer count, fall back to the whole sector with SMALL_PEER_GROUP. Median and percentile for P/E, EV/EBIT, EV/Sales, P/FCF and FCF yield. Peers with EXTREME_VALUE are left out of medians and listed.
3. DCF: explicit years at one growth rate, terminal growth, discount rate. Output: value per share, and the terminal value's share of the total. Reverse DCF: the growth today's price implies.
4. Ranges and defaults from config. Negative free cash flow gives n/m with a reason.
5. API and CLI: `glint valuation ADBE --dcf growth=8 discount=9 terminal=3`.

**Done when**

- [ ] Five golden DCF cases match a hand-built spreadsheet within 0.1%.
- [ ] Reverse DCF round-trips: plugging the implied growth back in gives today's price within 0.1%.
- [ ] Every output lists its inputs with their sources.

#### WT-26 · fund-core ★ (wave 7, L)

**Goal.** The paper fund without agents: clock, broker, ledger, positions, NAV, risk and outcome reviews.

**Owns.** `engine/glint/fund/` except `mandate.py` and `limits.py`, `engine/glint/api/routers/fund.py`, tests, a synthetic fund history for mocks, `docs/decisions/WT-26.md`.

**Steps**

1. Clock: system and replay clocks. Nothing reads "today" directly.
2. Paper broker: an order fills at the next session's close in `prices_daily`, plus slippage from config. No price means a rejection with a reason. Splits adjust quantity and cost. A ticker that stops trading is frozen at its last close and flagged.
3. Ledger: every event appended to `ledger_events` with the previous event's hash. Positions and cash are derived from fills.
4. NAV: one snapshot per session, with SPY alongside; price return only (D18).
5. Risk: exposure by sector and by name, cash, drawdown, annualised volatility, beta against SPY (n/a with a reason below 20 sessions).
6. Outcome reviews at 30 and 90 days: return against SPY since the fill, and which exit triggers fired.
7. Drawdown brake: at −15% from the peak, an event switches the fund to human mode.
8. API and CLI: `glint fund init --capital 1000000`, `glint fund nav`, `glint fund ledger --tail 20`, `glint fund replay`.

**Done when**

- [ ] On every replayed session: NAV equals cash plus the sum of quantity × close; fills happen only at session closes; cash never goes negative; the hash chain verifies.
- [ ] A replay over fixture prices matches a hand-checked spreadsheet for three sessions.
- [ ] A split between entry and today leaves NAV unchanged (test).

#### WT-27 · screener-company-ui (wave 7, L)

**Goal.** The screener on the new shell with the audit fixed, saved screens, and a company page built around a price chart.

**Owns.** `web/src/app/page.tsx` (the redirect), `web/src/app/screener/`, `web/src/app/saved/`, the frame, Overview tab and Sources tab of `web/src/app/company/[ticker]/`, `web/src/components/{screener,company}/`, their e2e specs, `docs/decisions/WT-27.md`.

**Steps**

1. Move the screener to `/screener` and redirect old links (D20).
2. Fix every audit item in `explore/` section 1: the sieve running off the edge, stacked tooltips, cut-off filter names, the unexplained score, SEC suffixes, raw validation messages, the cumulative "Include (n)" counts, dates in Plex.
3. Saved screens and watchlists on WT-12's API.
4. Company page: price chart with ranges, comparison against SPY or a peer, filing pins, drag to measure a move; tabs for Overview, Valuation, Filings, Calls and Sources. Overview shows business quality with sector percentiles, flags and key metrics in order of importance. History as small multiples with plain titles, only for series with at least three points. Filing numbers move to the Sources tab.
5. Ticker hover previews and display names everywhere.

**Done when**

- [ ] Each audit item has a test or a before-and-after screenshot in the PR.
- [ ] Links shared from v0.1 open the same screen.
- [ ] SPEC §5.10's budgets hold, and axe is clean in both themes.

#### WT-28 · fictional-calls (wave 7, M)

**Goal.** Transcripts in the shape a vendor would deliver, a generator for fictional ones, and the stress features that need no model.

**Owns.** `engine/glint/calls/` except `classifier.py`, `engine/glint/api/routers/calls.py`, values in `config/stress.yaml` and `config/lexicons/`, tests and fixtures, `docs/decisions/WT-28.md`.

**Steps**

1. Transcript model: call details, participants (name, role, management or analyst) and segments (prepared or Q&A, speaker, text, order).
2. Generator, built from code templates with no model: twelve fictional companies, eight quarterly calls each. It plants hedging, deflected questions and a tone shift in a chosen quarter, and stores the true labels beside each call. Deterministic by seed.
3. Lexicons: our own lists. If we ever want the Loughran–McDonald lists, check their licence first, especially for a paid version.
4. Features: rates per 1,000 words by section; Q&A minus prepared remarks; a percentile against the company's own earlier calls (at least four, otherwise "not enough history").
5. A stress read with evidence spans and a detector version. CLI: `glint calls synth --seed 7`, `glint calls read fict-03-2026q3`.

**Done when**

- [ ] The same seed gives the same bytes.
- [ ] Features recover the planted rates within tolerance.
- [ ] Every rule in §4.6 has a test.

#### WT-29 · research ★ (wave 8, L)

**Goal.** Type a ticker and get a report where every number has a source and a timestamp.

**Owns.** `engine/glint/research/` with its prompts, `engine/glint/api/routers/research.py`, tests, `docs/decisions/WT-29.md`.

**Steps**

1. Digest, a pure function (Taproot's idea): company, key figures, history, flags, valuation (comps and a base-case DCF), filing excerpts. The page, the deck and the agents all read it.
2. Claims: every figure in the digest becomes a claim with value, unit, source, period, accession, filed date and build id.
3. Narrative per section through the gateway, on the research surface: business; industry and peers; numbers; valuation; bull case; bear case; key risks; catalysts (dated items from filings, and the next SEC filing deadline, only).
4. A plain report when the model is unavailable or the budget is spent, saying which.
5. Reports stored as immutable versions (build, accessions, prompt version). API and CLI: `glint research ADBE [--no-llm]`.

**Done when**

- [ ] Every number in a stored report resolves to a claim (test).
- [ ] Without an API key the report renders in full apart from the narrative, and says why.
- [ ] Three reports are hand-checked against their filings, with the checks in the PR.
- [ ] Cost per report is logged; expect about $0.13.

#### WT-30 · call-classifier (wave 8, M)

**Goal.** Label each analyst question as answered, partly answered or deflected, with the quote that shows it, and measure how well that works on fictional calls.

**Owns.** `engine/glint/calls/classifier.py` and its prompt, `evals/calls/`, `docs/research/stress-validation.md`, `docs/decisions/WT-30.md`.

**Steps**

1. For each question-and-answer pair, the fast model returns a label and a span; the span must appear verbatim in the answer.
2. The non-answer rate joins the stress read.
3. Evaluation against the generator's labels plus 30 hand-written hard cases. `glint calls eval` prints precision and recall.
4. Write the validation study for real transcripts: data needed, return windows (1, 5 and 60 days) and the next filing's results, sector-matched baselines, a held-out final year, and the result that would let agents see the score.

**Done when**

- [ ] Precision and recall are recorded; target precision of 0.8 or better on "deflected".
- [ ] Spans are always verbatim (test).
- [ ] The study design exists. `agent_visible` stays false.

#### WT-31 · research-calls-ui (wave 8, M)

**Goal.** The research narrative, the Valuation, Filings and Calls tabs, and the calls reader.

**Owns.** `web/src/components/{research,calls}/`, the narrative block it adds to WT-27's Overview tab, the Valuation, Filings and Calls tab contents, `web/src/app/calls/`, `docs/decisions/WT-31.md`.

**Steps**

1. Overview narrative with each claim's source on hover and focus.
2. Valuation: DCF sliders computed by the server, the comps table, the growth today's price implies.
3. Filings: sections, risk headings, customers and expiries, quoted and linked to EDGAR.
4. Calls tab on real companies: "No transcript source yet." The `/calls` area lists the fictional companies with the reader: highlighted spans, history against their own earlier calls, "Fictional" on every screen.

**Done when**

- [ ] Every number on the research page shows its source on hover or focus (fixture test).
- [ ] Fictional content can't render under `/company/` (test).
- [ ] axe is clean in both themes.

#### WT-32 · pitch (wave 9, M)

**Goal.** Turn a research report into a long or short pitch, and export it.

**Owns.** `engine/glint/pitch/` with its prompts, `engine/glint/api/routers/pitches.py`, `web/src/app/pitches/`, `docs/decisions/WT-32.md`.

**Steps**

1. Sections: thesis, variant view, valuation, catalysts, risks, what would change our mind, sizing.
2. Prose through the gateway on the fund surface (a pitch takes a side). Numbers come only from the digest. Sizing comes from the limit checker, never the model.
3. Exports: PPTX in the Assay theme (python-pptx), and a print layout for PDF.
4. CLI: `glint pitch ADBE --long --pptx out.pptx`.

**Done when**

- [ ] Every number in the PPTX appears in the digest (a test reads the file back).
- [ ] Short pitches export; the v1 fund refuses to act on them (test).
- [ ] Export works without a model, with the prose sections marked empty.

#### WT-33 · agent-room ★ (wave 9, L)

**Goal.** An analyst, a risk manager and a PM debate each proposal under the mandate. You approve or reject. Approved trades fill at the next close.

**Owns.** `engine/glint/agents/` with its prompts, `engine/glint/api/routers/room.py`, `evals/agents/`, `docs/decisions/WT-33.md`.

**Steps**

1. Roles and answer schemas. Analyst: action, ticker, size, thesis, variant view, cited claims, exit triggers, review horizon, conviction. Risk: concerns, the largest size it accepts, reasons. PM: approve, resize or reject; size; exit triggers; reasons.
2. Order of play: analyst, limit check, risk, at most one analyst revision, limit check, PM, your decision (autonomous comes in WT-35), a final limit check at decision time, then the order.
3. Inputs built in code: the digest, the book, limit results, the name's return correlation with each holding over 120 sessions, earlier decisions and outcomes on the same ticker.
4. Every turn goes through grounding on the fund surface. A turn that fails twice is stored as withheld and the debate stops.
5. One SSE event per finished turn (D21). Approval may set any size up to the checked maximum, with an optional reason.
6. Runner: `glint fund run` takes candidates from the fund's saved screens, skips names without a current report, stops at the run budget, and makes at most N proposals a day.
7. The autonomous path exists in code but can't be reached until WT-35's gate.
8. An eval set in `evals/agents/` (planted limit breaches, invented numbers, missing reports), run by `make eval-agents`: manual, because it costs money.

**Done when**

- [ ] End to end on the synthetic build with recorded answers: proposal, resize by the limit checker, approval, fill at the next close, and a ledger showing every turn with model, prompt version and inputs.
- [ ] A planted over-limit proposal is resized or blocked. A planted invented number never reaches the ledger as grounded.
- [ ] Debate cost is logged; expect about $0.15.

#### WT-34 · fund-ui ★ (wave 9, L)

**Goal.** The dashboard, the fund page, the ledger and the agent room on screen.

**Owns.** `web/src/app/page.tsx` (the dashboard replaces the redirect), `web/src/app/{fund,room,settings}/`, `web/src/components/{dashboard,fund,room}/`, their e2e specs, `docs/decisions/WT-34.md`.

**Steps**

1. Dashboard: NAV against SPY, headline figures, the screen-to-position funnel, real agent activity, screen leaders, watchlist; panels rearranged by drag and saved per owner.
2. Fund: positions with sparklines, exposure bars with limit lines, drawdown, risk figures, and ledger rows that open to show who proposed, why, what risk said and the outcome.
3. Agent room: turns as they arrive, a conviction meter labelled as the agents' opinion, mandate checks, approve and reject, one fill moment.
4. Settings: theme, the mandate editor (a change makes a new version), month-to-date model spend against the budget.
5. Milestones that measure skill, not luck: the first 90-day review, a full quarter ahead of SPY, an exit trigger that did its job. Nothing for a green day.
6. First run, in three steps: run a preset, open a company, start the fund with $1,000,000 and the default mandate.

**Done when**

- [ ] Playwright in mock mode covers approve, reject, resize and the first run.
- [ ] Every figure on these pages comes from the API; the browser does no NAV arithmetic.
- [ ] Reduced motion is respected, and axe is clean in both themes.

#### WT-35 · autonomous (wave 10, M)

**Gate before starting (D8):** at least 90 days since the first human-approved decision, and at least 20 decisions with a 30-day review. Both numbers live in `config/agents.yaml`.

**Goal.** Let the agents run the paper fund on their own, with switches that stop them.

**Owns.** `engine/glint/agents/autonomy.py`; the kill switches in `engine/glint/fund/` (agreed with WT-26's owner); `scripts/launchd/` (the fund run after the refresh); the mode controls in `web/src/app/settings/`; `docs/decisions/WT-35.md`.

**Steps**

1. The gate, checked in code on every run.
2. Kill switches: one manual switch, plus automatic triggers (the drawdown brake, grounding failures above a daily rate, a build or prices older than N sessions, the budget reached). Each writes an event and returns the fund to human mode.
3. A scheduled run after the 09:15 refresh, with a macOS notification for each decision.
4. A daily digest on the dashboard.

**Done when**

- [ ] The gate blocks until it's met (replay-clock test).
- [ ] Each kill switch is tested.
- [ ] Seven days of autonomous runs on the paper fund, with logs.

## 6. Waves, rounds and milestones

```
Wave 5    WT-18 foundation-v2             (everything below needs it)

Wave 6    WT-21 llm-gateway ★     WT-20 prices-in-build ★     WT-22 mandate-limits
          WT-19 data-trust        WT-12 saved-screens         WT-23 design-system

Wave 7    WT-24 filing-text
          WT-25 valuation               ◀ 19
          WT-26 fund-core ★             ◀ 20, 22
          WT-27 screener-company-ui     ◀ 12, 19, 20, 23
          WT-28 fictional-calls

Wave 8    WT-29 research ★              ◀ 19, 21, 24, 25
          WT-30 call-classifier         ◀ 21, 28
          WT-31 research-calls-ui       ◀ 27, 29, 30

Wave 9    WT-32 pitch                   ◀ 22, 29
          WT-33 agent-room ★            ◀ 21, 22, 26, 29
          WT-34 fund-ui ★               ◀ 23, 26, 33

Wave 10   WT-35 autonomous              ◀ 33, 34, and the gate (D8)
```

**Critical path:** WT-18 → WT-21 → WT-29 → WT-33 → WT-34 → WT-35, with WT-20 → WT-26 → WT-33 alongside.

**Suggested rounds** (at most three active):

| Round | Worktrees |
|---|---|
| E | WT-18 alone |
| F | WT-21 ★, WT-20 ★, WT-23 |
| G | WT-22, WT-19, WT-12 |
| H | WT-26 ★, WT-24, WT-25 |
| I | WT-29 ★, WT-27, WT-28 |
| J | WT-30, WT-32, then WT-31 once WT-30 merges |
| K | WT-33 ★, then WT-34 ★ |
| L | WT-35, once the gate is met |

**Milestones** (these replace SPEC Part 6's M5 and M6):

| Milestone | Worktrees | You can… |
|---|---|---|
| M5 Foundation v2 | 18 | Run `glint --help` and see the whole plan as stubs |
| M6 Trustworthy base | 19, 20, 12, 21, 22, 23 | Use today's screener on the new Night shell; every build carries prices; the model gateway and its budget work (`glint llm usage`) |
| M7 Research, pitches, call reader | 24, 25, 27, 28, 29, 30, 31, 32 | Save screens, open a company and get a sourced report, drag the DCF, export a pitch deck, read fictional calls with the stress highlights. Tag `v0.2.0` |
| M8 Paper fund, you approve | 26, 33, 34 | Watch agents debate, approve or reject, see fills, NAV against SPY and the ledger. Tag `v0.3.0` |
| M9 Autonomous, earned | 35 | Let the agents run the paper fund, with kill switches. Tag `v0.4.0` |

## 7. Testing additions

Everything in SPEC §5.8 still applies. New:

| What | How |
|---|---|
| No network in tests | Sockets blocked in the engine test run; model calls replay recordings from `engine/tests/fixtures/llm/` |
| Grounding | Planted invented numbers, invented tickers and verdict phrases are rejected; the fallback path renders |
| Budget | A simulated month-to-date of $50 refuses the next call before sending it |
| Owner scoping | Every user table has `owner_id NOT NULL`; every repository query filters by owner |
| Append-only | UPDATE and DELETE fail on every insert-only table; the ledger's hash chain verifies |
| Fund invariants | NAV equals cash plus positions at every session; fills only at closes; cash never negative; splits don't move NAV |
| Limits | Property tests: no filled order at the checked size breaks a limit |
| Valuation | Golden DCF cases from a hand-built spreadsheet; reverse DCF round-trips |
| Research | Every number in a report resolves to a claim |
| Fiction | Fictional ids never match SEC names or tickers; fictional calls never render on a real company page |
| Formatter parity | Python and TypeScript formatters agree on a shared table |
| Themes | Contrast and axe for both Night and Assay |
| Evals (manual, they cost money) | `glint calls eval`, `make eval-agents`: run by hand, results recorded in the decisions file |

## 8. Cost and budget

List prices checked on 2 Dec 2026: Claude Sonnet 5.5 at $2 per million input tokens and $10 per million output; Haiku 5.5 at $0.10 and $0.50 for prompts up to 100,000 tokens; the Batch API halves both.

| One full cycle on one ticker | Model | Tokens in / out | Cost |
|---|---|---|---|
| Research narrative | Sonnet 5.5 | 50k / 3k | $0.13 |
| Stress read, about 15 Q&A pairs | Haiku 5.5 | 20k / 2k | under $0.01 |
| Pitch | Sonnet 5.5 | 15k / 3k | $0.06 |
| Debate, five turns | Sonnet 5.5 | 60k / 3k | $0.15 |
| **Total** | | | **about $0.35** |

$50 a month covers about 140 full cycles at list prices, more with caching. Tests cost nothing. Ishar sets the $50 limit in the Anthropic Console; Glint enforces the same figure, plus the $1.00 per-run cap, in code. The API is billed separately from a Claude.ai plan.

## 9. Later

### 9.1 Seams the earlier work leaves for a trading algorithm

- **Point-in-time facts:** every figure keyed by the date it became public (WT-14 below).
- **Signal:** anything that scores tickers on a date (a preset's rank, a stress read, an agent's conviction) has one shape: `score(as_of, universe) -> {cik: value}`. Defined in WT-18, implemented later.
- **Broker:** the paper broker, an Alpaca paper adapter and any live broker share `submit`, `positions` and `fills`. The fund never knows which one it's using.
- **Clock:** nothing reads "today" directly, so the same code runs live or in replay.

### 9.2 Deferred worktrees

| WT | Now |
|---|---|
| 13 nl-screens | Unchanged in purpose; it must use the WT-21 gateway (tool surface). After M7. |
| 14 history-pit | Rescoped: compute metrics as of past dates from `first_filed_value` and `first_filed_date` and the snapshot archive; research delisted companies. Required before any backtest result appears in the UI. The paper fund's own record (WT-26, WT-34) isn't a backtest: it's what happened on paper since inception. Then a backtest engine and Signal implementations. |
| 15 deploy-schedule | Becomes the "go public" worktree, only if Glint is shared: accounts, payments, Postgres, a business price-data licence, per-owner budgets, hosting, legal review. |
| 16 foreign filers, 17 restatements | Reserved, as before. |
| (new, later) | An Alpaca paper broker adapter (free paper trading, same API as live) as a realism check on the paper broker. |
| (new, later) | Shorts in the fund, with a stated borrow-cost assumption. |
| (new, later) | Real transcripts and the validation study in `docs/research/stress-validation.md`, if Ishar decides to buy a transcript source. |

### 9.3 Going public: what changes

- **Price data:** Massive's individual plans cover one person's own use; showing data to other people needs a Business subscription. Any other price vendor needs a commercial licence too.
- **SEC data** stays free to build on.
- Login and payments; per-owner budgets in place of the single cap; Postgres in place of SQLite (the schema is written for it); hosting; legal advice on paid access to an AI paper fund, keeping the line drawn in D3.

### 9.4 Before real money

None of this is planned. All of it would have to be true first:

- At least a year of paper record with outcomes, and a backtest on point-in-time data that agrees with it.
- Kill switches: one button, plus automatic triggers (drawdown, error rate, stale data) that freeze or flatten.
- Limits enforced twice: in Glint and at the broker.
- Secrets in a vault, not `.env`. A broker key that can trade but never withdraw.
- Human approval for every live order at first, then approval gated by size.
- Legal advice: trading your own money is one thing; managing or advising anyone else's is regulated in the US and the UK.
- Tax records exported from the ledger.

## 10. Risks

| Risk | What we do about it |
|---|---|
| Agents build confident theses on bad data | WT-19 first; EXTREME_VALUE and coverage reach the agents; grounding; claims with sources |
| Model spend creeps up | Monthly and per-run caps in code; caching; Haiku for classification; spend shown in Settings |
| The UI rebuild breaks shared links | Redirect tests from v0.1 URLs; URL state kept as it is |
| Fiction leaks onto real pages | The §4.6 rules, enforced by the database and tests |
| A short paper record gets read as skill | Outcome reviews against SPY; the fund shows only its own logged record; no backtest results until WT-14 |
| A model or prompt change shifts behaviour unnoticed | Model and prompt version stored on every turn; cache keyed by both; evals rerun on any prompt change |
| Going public without a data licence | §9.3, checked before anything is shared |

## 11. Documents WT-18 changes

| Document | Change |
|---|---|
| `CLAUDE.md` | Principles (§3); commands table rows marked *(planned)* for every new command; a "Start here" line pointing to `PLAN.md` |
| SPEC §1.1, §1.4 | The pitch gains research and the paper fund. "Not a buy/sell tool" applies to research; the fund's paper decisions are D3. "Not Taproot" becomes "Taproot's ideas, not its code" |
| SPEC §1.5, §1.6 | §3 of this plan; Taproot's section rewritten to D2 |
| SPEC §2.2 | New features F26 onwards, one per worktree; F25 dropped |
| SPEC §3.4 | Night default, Assay second; points to `docs/DESIGN.md` |
| SPEC §4.7 | `user.sqlite` (D16), the §4.4 tables, `prices_daily` and `price_splits` in builds |
| SPEC §4.9 | Licensing for a public version (§9.3) |
| SPEC §5.2, §5.5, §5.6 | New packages, endpoints and variables (§4.1, §4.7, §4.8) |
| SPEC Part 6 | M5–M9 from §6 replace M5 and M6; the two-week rule is gone (D19) |
| `docs/worktrees/README.md` | Waves 5–10, the ownership rows for new paths, rounds E–L, the parallel web rule (§4.9) |
| `docs/STATUS.md` | Rows for WT-18 to WT-35; WT-12 marked rescoped; WT-13, 14 and 15 marked deferred |

## Sources (checked 2 Dec 2026)

- Claude API pricing: https://platform.claude.com/docs/en/about-claude/pricing
- Massive, which plan covers showing data to others: https://massive.com/knowledge-base/article/which-plan-do-i-need-to-show-massive-data-in-my-app
- Massive market data terms: https://massive.com/legal/market-data-terms-of-service
- Alpaca paper trading: https://alpaca.markets/blog/paper-trading-api
- Alpaca market data plans: https://docs.alpaca.markets/docs/about-market-data-api
- FMP plans (transcripts on Ultimate only): https://site.financialmodelingprep.com/api/pricing-md
- Lightweight Charts licence and attribution: https://tradingview.github.io/lightweight-charts/docs
