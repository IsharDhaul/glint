# WT-25 · valuation

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 7 | M | WT-18, WT-19 | `wt25-valuation` | `worktree-wt25-valuation` | api 8025 / web 3025 |

**Goal.** Comps and a simple DCF in code, with assumptions that a person or an agent sets inside configured ranges.

**Owns.** `engine/glint/valuation/` (including `valuation/cli.py`), `engine/glint/api/routers/valuation.py`, values in `config/valuation.yaml`, tests, golden DCF rows, `docs/decisions/WT-25.md`.

**Reads / must not touch.** `PLAN.md` (in full, especially §2 decisions, §3 principles, §4 architecture), `CLAUDE.md`, `docs/worktrees/README.md`. `contracts/valuation.py`, `contracts/config.py` (`ValuationConfig`), the `valuations` table, the build. Must not touch: metrics formulas.

**Stubs waiting for you.** `glint valuation` (`valuation/cli.py`); `GET /api/valuation/{ticker}/comps`, `POST /api/valuation/{ticker}/dcf`; `config/valuation.yaml` with every value `null` to set. WT-18 left stubs for this worktree: fill them in, never move them.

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
- [ ] Every `null` in `config/valuation.yaml` is set, each with a decision line.

**Tests.** Golden DCF rows; reverse-DCF round trip; comps fallback; n/m on negative FCF.

**Demo.** `glint valuation ADBE --dcf growth=8 discount=9 terminal=3` · `curl -s localhost:8025/api/valuation/ADBE/comps`

**Decisions to record** (`docs/decisions/WT-25.md`). Every DCF default and range; peer rules; size band.

**Gotchas.** Assumptions are labelled choices (principle 10), stored with `set_by`. Code computes every number.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-25 (valuation).
Your brief: docs/worktrees/WT-25-valuation.md. Read PLAN.md in full first; this brief is PLAN.md §5.2 / §9.2.
Build the five golden cases in a spreadsheet by hand first. Never invent inputs.
```
