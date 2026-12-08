# WT-68 · nebula-cost-levers

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 14 | M | WT-66, or earlier if month-to-date spend passes $20 | `wt68-nebula-cost-levers` | `worktree-wt68-nebula-cost-levers` | api 8068 / web 3068 |

**Build with:** Opus 5.5, effort medium; high for step 3 (the Batch API). **Runtime model spend:** at most $2 (one batch round trip, one Opus PM turn, recordings).

**Goal.** Keep a nightly Nebula inside the $50 cap as it does more. Each purpose can name its model, the shared context can cache for an hour, scheduled work can go through the Batch API at half price, and a spend ladder cuts optional work before the cap is reached.

**Owns.** `engine/glint/llm/` (client, transport, budget, cache, usage), the values in `config/llm.yaml`, new recordings, `engine/tests/llm/`, `docs/decisions/WT-68.md`. Contract changes through README §8.6 if `llm_calls` needs a batch id or a TTL column.

**Reads / must not touch.** `docs/nebula/NEBULA.md` (N7, N8), the WT-21 and WT-54 decisions, Anthropic's pricing, prompt-caching and batch-processing pages (check the dates). Must not touch: grounding rules (`grounding.py`), the $50 and $1 caps themselves, `agents/` beyond reading which purposes exist.

**Steps**

1. **Model per purpose.** `models.by_purpose` in `config/llm.yaml`, falling back to `reasoning` and `fast`. Add Opus 5.5's prices with the date checked. Set `agent_pm` and `reflection` to Opus 5.5 (N8); every other purpose keeps its model. The budget estimate uses each call's own model.
2. **One-hour cache.** A `ttl` option for the shared context that every turn of a run re-reads; the one-hour write price in config. Record hit rates in `llm_calls` and report them in `glint llm usage`.
3. **Batch path (N7).** Scheduled, independent calls only: holding-review analyst turns, the weekly reflection, evidence labels. Submit after the refresh, then poll. Each result goes through grounding exactly as a live answer does; a retry after a failed check is a single live call. If results aren't back by `batch.deadline` (config, New York time), the run falls back to live calls. The room you watch never batches.
4. **Spend ladder.** Thresholds in config: at `ladder.reduce_usd` (start at $40) month-to-date, reviews run only for triggered names and the reflection is skipped; at `ladder.essential_usd` ($48), only debates you start yourself run. Each step writes an event and shows in `glint llm usage`.
5. **Report.** `glint llm usage --by purpose --by model`, with batch and cache savings.

**Done when**

- [ ] Each ladder step has a test on a simulated month-to-date.
- [ ] A recorded batch round trip replays with no network; a planted grounding failure in a batch result retries live once.
- [ ] The deadline fallback has a test on a replay clock.
- [ ] A real week's cost compared with the estimate, in the decisions file.

**Tests.** Model routing; prices per model; TTL; batch submit, poll and replay; ladder; deadline.

**Demo.** `glint llm usage --by purpose --by model`

**Decisions to record.** Purposes on Opus; TTL use; batch deadline; ladder thresholds.

**Gotchas.**
- Batch cache hits are best-effort; don't count on them in estimates.
- Haiku 5.5 costs more above 100,000 prompt tokens; the gateway already refuses that, so keep it.
- Opus 5.5 at $4 in and $20 out on one PM turn a day is about $3 a month; check that it stays there.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-68 (nebula-cost-levers).
Your brief: docs/worktrees/WT-68-nebula-cost-levers.md. Read docs/nebula/NEBULA.md and the WT-21 decisions first.
Grounding rules don't change. The room never batches. Budget $2.
```
