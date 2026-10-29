# Glint

Glint sifts every US-listed company that files with the SEC. You can see why each one passed,
how close the near misses came, and where every number came from.

*Educational tool. Not investment advice.*

## Quickstart

Needs [uv](https://docs.astral.sh/uv/) and Node 22+.

```bash
cp .env.example .env          # set GLINT_SEC_USER_AGENT to your own contact address
make setup                    # uv sync + npm ci
make check                    # lint, typecheck and tests (engine + web)
make synthetic                # build a synthetic DB (data/builds/synthetic.duckdb)
make dev-api                  # API on :8000  → curl localhost:8000/api/meta
make dev-web                  # UI on :3000
```

## Layout

- `engine/` — Python package `glint` (CLI: `uv run glint --help`)
- `web/` — Next.js UI
- `config/` — metric registry, XBRL concepts, sectors, thresholds, presets
- `contracts/` — generated OpenAPI + Screen JSON Schema (`make contracts`)
- `docs/` — spec, design, worktree briefs, status, decisions

Start with `CLAUDE.md`, then `docs/SPEC.md` and `docs/worktrees/README.md`.
