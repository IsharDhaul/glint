# WT-56 · data follow-ups

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 12 | M | none (engine only) | `wt56-data` | `worktree-wt56-data` | api 8056 / web 3056 |

**Goal.** Fix the data hand-offs that earlier worktrees left open (audit of 7 Dec 2026), each checked against its filing. Queued: it touches no web code, so it can start whenever a slot is free.

**Owns.** For these items only: `config/concepts.yaml`, `config/cik_predecessors.yaml`, `config/sectors.yaml`, `config/share_classes.yaml`, `engine/glint/financials/`, `engine/glint/universe/`, `engine/glint/metrics/` (with a decisions line per change under the owning WT's file), `docs/decisions/WT-56.md`.

**Steps** (one commit each, with the filing quoted)

1. ADBE `total_debt` misses `DebtCurrent` (WT-29 → WT-03).
2. Map KO's `OtherShortTermInvestments` (WT-29).
3. `cik_predecessors` entry for NVRI's successor CIK 0002104052 (WT-03).
4. ADS-priced tickers multiplied by ordinary-share counts: AKTX ($1.26T), ONC. Find out why V's market cap is null (STALE_DATA) (WT-19).
5. SIC mapping: 3826/3829, 5122, 4400, 7389 and midstream. Crypto and commodity trusts are classed `operating` (WT-19).
6. Move the universe defaults out of code (the $1M dollar-volume floor and the excluded kinds in `contracts/screen.py`) into config (principle 8). This is a CONTRACT change.
7. A check that every null in a real build has a reason (principle 3), added to `glint audit`.
8. Share-class triage: RPC's dividend wording (ask Ishar), RANI (needs code), and the 13 SPAC-like names never triaged (WT-01).

**Done when**

- [ ] Each item fixed with 2–3 values checked against the filing by hand (README rule 9), or recorded as declined with a reason.
- [ ] Golden values and `glint smoke` still pass; `glint audit` shows no null without a reason.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-56 (data follow-ups).
Your brief: docs/worktrees/WT-56-data-followups.md. Read PLAN.md §3 and CLAUDE.md Gotchas first.
Every change quotes its filing; thresholds and defaults live in config.
```
