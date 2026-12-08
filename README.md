# Glint

**Your personal agentic hedge fund, on paper.** Glint screens every US company that files with the SEC, writes sourced research, builds pitches, and lets a team of AI agents argue about trades. A written mandate limits every trade, and you approve each one.

> **Work in progress.** v0.1.0 (the screener) is tagged. Research, pitches, the call reader and the paper fund work, but they are still being checked on real data. Expect rough edges.
>
> *Educational tool. Not investment advice. Paper money only: nothing in Glint can move real money.*

## Principles

- **Every number comes from a source.** SEC XBRL filings come first; market prices come second and are labelled. A missing value shows as missing, with the reason.
- **Code computes and the model writes.** AI never supplies a number. Every figure in its prose must trace back to a filing, a price or a calculation in code.
- **Limits are code.** The mandate is a pure function, checked when a trade is proposed and again when it is decided. The fund's ledger is append-only.

## Try it (synthetic data, no downloads)

Needs [uv](https://docs.astral.sh/uv/) and Node 22+.

```bash
cp .env.example .env
make setup        # uv sync + npm ci
make synthetic    # a 6,000-company synthetic build
make dev          # UI on http://localhost:3000, API on :8000
```

Or the UI alone, with no API: `NEXT_PUBLIC_GLINT_MOCK=1 make dev-web`.

Web environment variables (inlined when the web app is built, or read by `make dev-web`; a production build needs rebuilding after a change):

| Variable | What |
|---|---|
| `NEXT_PUBLIC_GLINT_API_URL` | The API's address (default `http://localhost:8000`) |
| `NEXT_PUBLIC_GLINT_MOCK=1` | Mock mode: synthetic JSON from `web/mocks`, no API |
| `NEXT_PUBLIC_GLINT_CALLS=1` | Shows the call reader (`/calls`), hidden by default ([WT-61](docs/decisions/WT-61.md)) |

## Real data

Set `GLINT_SEC_USER_AGENT` in `.env` to your name and email, as the SEC requires. `MASSIVE_API_KEY` (prices) and `ANTHROPIC_API_KEY` (written research, agents) are optional. Without them, Glint says what's missing and shows the plain view.

```bash
cd engine
uv run glint ingest sec                     # SEC bulk files, ~6 GB
uv run glint ingest prices --backfill 300   # daily bars
uv run glint refresh                        # build, check, swap in
cd .. && make dev
```

## Develop

`make check` runs lint, types and tests. `make e2e` runs Playwright. Start with [CLAUDE.md](CLAUDE.md) for the rules and commands, then [docs/STATUS.md](docs/STATUS.md) for what's being built.

| Path | What |
|---|---|
| `engine/` | Python (uv, DuckDB, polars, FastAPI): ingest, metrics, screens, research, fund |
| `web/` | Next.js UI |
| `config/` | Metrics, concepts, thresholds, presets, the mandate |
| `docs/` | Spec, plan, design, worktree briefs, decisions |

Security issues: see [SECURITY.md](SECURITY.md).
