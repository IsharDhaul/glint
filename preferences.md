# Ishar's project preferences

Standing conventions for Claude Code projects. Distilled from Taproot (Next.js + TypeScript, Oct 2026), translated into Python defaults for future Python work. Project-specific rules still go in each repo's own CLAUDE.md; this file is the baseline.

---

## 1. How a project is set up

- **Docs at the root, each with one job**
  - `SPEC.md` — the full brief: what it does, phases, smoke-test list. Written before code.
  - `CLAUDE.md` — conventions + a commands table (every command, one line on what it does) + known gotchas.
  - `DESIGN.md` — visual system, only if there's a UI.
  - `DECISIONS.md` — one dated line per non-obvious choice: what was chosen and why. Add a line whenever a real-world edge case forces a change.
- **Build in phases.** Phase 0 = scaffold + data client + cache. One commit per phase, named for what it delivers ("Phase 3: valuation with market data, history and peers").
- **One focused change per request.** Keep everything that already works; never lose data between versions.
- **Secrets**: `.env.example` committed with every variable and a comment; real values in a gitignored local env file. The app must run (degraded) when optional keys are missing, and say why.
- **CI from day one**: GitHub Actions on push/PR to `main` running typecheck → lint → tests. Tests need no network and no secrets.
- **Review before merge**: run a code-review subagent in a worktree on big changes, then fix its findings in a separate commit.

## 2. Data & finance principles (never break)

1. **If a number matters, it comes from the source document** (SEC filings first). Market data is a labelled second tier. News, social and AI never supply numbers.
2. **State your definition.** Every computed metric carries its formula, source tag/field and period, visible to the user.
3. **Never fabricate.** Missing → `None` plus a short note explaining why, displayed as "—". No guessed or estimated values. Partial inputs: treat as 0 *only with a note*; missing core inputs make the result null.
4. **Questions, not verdicts.** Flags ask questions; no buy/sell language. "Educational tool. Not investment advice."
5. **Compute it yourself.** Ratios and multiples use our own formulas on source fundamentals, not provider-computed ratios.
6. **AI is grounded or it's not shown.** Prose only; validated against a schema; every number in the output must appear verbatim in the input; one retry, then fall back to the deterministic view. AI output is always labelled and sits beside the source, never instead of it. Never trust model-written identifiers (tickers) — map names through a real index.
7. **Thresholds live in one config file**, compared with a small float tolerance.

## 3. Code conventions

- **Validate all external data at the boundary** with a schema; strip unused fields before caching.
- **Single gateway per external source.** Every SEC call goes through one client: User-Agent header, global throttle (~6–7 req/s for SEC), retries on 429/5xx/network errors, cached. Never call the API directly elsewhere.
- **Provider interfaces** for swappable sources (e.g. `MarketDataProvider` with a Yahoo implementation). Every call cached, time-limited, and raising one error type. A provider failure degrades its section, never the whole app.
- **Cache**: JSON files in a `.cache/` dir + in-memory layer, in-flight dedupe, serve stale on error. Explicit TTLs per data type. Cache keys carry a schema version (`sec:submissions:v1:<cik>`) — bump it when the stored shape changes.
- **Pure core, impure edges.** Parsing, analysis, ranking and formatting are pure functions with tests; network/env code is isolated.
- **Errors are scoped.** One failing source never blanks the page. Expected states ("not covered", "no data") are normal responses with `{error, message}`; only real failures are 5xx.
- **Strict typing.** No unchecked indexing into lists of filings/facts.
- **Units are explicit**: percentages stored as fractions, `pp` for percentage points, `x` for multiples.
- **Every feature gets a CLI script** that prints its output for real tickers (`numbers AAPL KO`, `valuation NVDA`), plus a `smoke` script over a fixed ticker list that exits non-zero on any failure.
- **Tests use real, trimmed fixtures** (saved by a `fixtures` script), never live calls. Tests write to a temp cache dir, not the real one.
- **Standard test tickers**: AAPL, KO, MU, KHC, NVDA, RIVN, TSM (20-F, TWD), ASML (IFRS), plus share classes (BRK) and typos for search.

## 4. Python stack (defaults)

| Job | Use | Taproot equivalent |
|---|---|---|
| Env + deps | **uv** (`pyproject.toml`, lockfile) | npm |
| Lint + format | **ruff** (`ruff check`, `ruff format`) | ESLint |
| Type checking | **pyright** in strict mode (or mypy `--strict`) | `tsc` strict |
| Tests | **pytest** (+ `pytest-recording`/fixtures for HTTP) | Vitest |
| Validation / models | **pydantic v2** | zod |
| Settings / secrets | **pydantic-settings** reading `.env` | `.env.local` |
| HTTP | **httpx** + **tenacity** for retries | fetch + custom retry |
| Rate limiting | simple global async limiter (or `aiolimiter`) | custom throttle |
| Caching | JSON files via own small module (or **diskcache**) | `lib/cache.ts` |
| Dataframes | **pandas** (or **polars** for big data) | — |
| Market data | **yfinance** behind a provider interface | yahoo-finance2 |
| HTML parsing | **selectolax** or **BeautifulSoup + lxml** | htmlparser2 |
| Fuzzy search | **rapidfuzz** (fallback only, after exact/prefix tiers) | Fuse.js |
| CLI scripts | **typer** | tsx scripts |
| LLM | **anthropic** SDK; model from env var | @anthropic-ai/sdk |
| Web API (if needed) | **FastAPI** | Next.js route handlers |
| Quick UI | **Streamlit**; real UI → Next.js like Taproot | Next.js |
| Charts | **plotly** (interactive) / **matplotlib** (static, PDFs) | Recharts |
| PDFs | **ReportLab** | print CSS |

Python layout:
```
project/
  pyproject.toml
  src/<pkg>/        # sec/, market/, analysis/, llm/, cache.py, settings.py
  scripts/          # one CLI per feature + smoke.py + fetch_fixtures.py
  tests/fixtures/
  .env.example
  CLAUDE.md  SPEC.md  DECISIONS.md
```

## 5. Web stack (when it needs a real front end)

Taproot's choices, kept as the default for web apps: Next.js (App Router) + React + TypeScript strict with `noUncheckedIndexedAccess`, Tailwind with theme tokens (no raw colours in components), zod, Vitest, ESLint flat config, Node 22+. All external calls server-side only. Chart colours checked for colour-blindness and contrast. Respect reduced-motion. Print to one A4 page where there's a printable summary.

## 6. Working style with Claude

- Structured but plain-spoken; direct recommendations over hedging.
- Say what changed and what didn't; flag uncomfortable trade-offs.
- Check numbers against the filing's own text before calling something done.
- Restart the dev server when modules look stale before debugging further.
- **End every answer with next steps**: what I should do now, in order, as concrete actions or commands. In a worktree-based project, also say which next worktrees can start, with their paste-in prompts, but only when their prerequisites are merged. If none can start yet, say nothing about worktrees.
