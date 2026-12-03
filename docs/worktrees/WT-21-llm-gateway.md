# WT-21 · llm-gateway ★

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 6 | M | WT-18 | `wt21-llm-gateway` | `worktree-wt21-llm-gateway` | api 8021 / web 3021 |

**Goal.** One gateway for every model call, with grounding, a budget, metering, a cache and offline tests.

**Owns.** `engine/glint/llm/` (including `llm/cli.py`), `engine/glint/jobs/`, `engine/glint/api/routers/usage.py`, `engine/glint/api/routers/jobs.py`, values in `config/llm.yaml`, `engine/tests/llm/`, `engine/tests/fixtures/llm/`, `docs/decisions/WT-21.md`.

**Reads / must not touch.** `PLAN.md` (in full, especially §2 decisions, §3 principles, §4 architecture), `CLAUDE.md`, `docs/worktrees/README.md`. `engine/glint/contracts/llm.py`, `contracts/user.py` (`llm_calls`, `jobs`), `contracts/config.py` (`LlmConfig`), `core/settings.py` (`GLINT_LLM_*`), `web/src/lib/format.ts`. Must not touch: any other package (only `llm/` may import `anthropic`; `tests/test_llm_gateway_rule.py` enforces it).

**Stubs waiting for you.** `glint llm usage`, `glint llm record` (`llm/cli.py`); `GET /api/usage`, `GET /api/jobs/{id}`; `llm_calls` and `jobs` tables; `config/llm.yaml` with `verdict_phrases: []` and `max_tokens: {}` to fill. WT-18 left stubs for this worktree: fill them in, never move them.

**Steps**

1. Client: `complete(purpose, prompt, inputs, schema, model_role, surface)`. Check the current SDK docs for structured output and prompt caching, and record the approach.
2. Prompts as files with a version in their front matter. The version is part of every cache key and every ledger row.
3. Formatter: `llm/format.py` with a parity test against `web/src/lib/format.ts` over a shared table of values.
4. Grounding, written fresh from Taproot's idea (PLAN.md §4.5): schema check; numbers only from inputs or the answer's own structured fields; every ticker resolved through the search index; one retry carrying the reason; then the plain view.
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

**Tests.** Replay recordings in `engine/tests/fixtures/llm/`; planted invented numbers, tickers and verdicts; a simulated month-to-date of $50.

**Demo.** `glint llm usage` · `curl -s localhost:8021/api/usage`

**Decisions to record** (`docs/decisions/WT-21.md`). Structured-output and caching approach (with the SDK doc date); the verdict phrase list; cache key shape; how cost is estimated before a call.

**Gotchas.** `config/llm.yaml` prices have `null` cache read/write prices: fill them from the pricing page with the date checked, or refuse to estimate. Default model ids live in config; env vars only override.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-21 (llm-gateway).
Your brief: docs/worktrees/WT-21-llm-gateway.md. Read PLAN.md in full first; this brief is PLAN.md §5.2 / §9.2.
Read the current Claude API docs for structured output and prompt caching before writing the client. Tests never call the network.
```
