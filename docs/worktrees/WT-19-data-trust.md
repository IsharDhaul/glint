# WT-19 · data-trust

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 6 | M | WT-18 | `wt19-data-trust` | `worktree-wt19-data-trust` | api 8019 / web 3019 |

**Goal.** Fix what an agent would build a wrong thesis on, before any agent exists.

**Owns.** These paths belonged to WT-01, WT-04 and WT-06, all merged; no other open worktree edits them while WT-19 is open: `config/sector_overrides.yaml`, plausibility bounds in `config/thresholds.yaml`, `engine/glint/universe/names.py` (new), the EXTREME_VALUE rule in `engine/glint/metrics/`, the messages in `engine/glint/screen/validate.py`, coverage in `engine/glint/quality/`, tests, `docs/decisions/WT-19.md`.

**Reads / must not touch.** `PLAN.md` (in full, especially §2 decisions, §3 principles, §4 architecture), `CLAUDE.md`, `docs/worktrees/README.md`. `NoteCode.EXTREME_VALUE`, `companies.display_name` and `MetricDefinition.coverage` (all added by WT-18, empty until now). Must not touch: the contracts themselves.

**Stubs waiting for you.** `companies.display_name` (nullable column), `NoteCode.EXTREME_VALUE` (value+info), `MetricDefinition.coverage` (null). WT-18 left stubs for this worktree: fill them in, never move them.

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

**Tests.** Whole-snapshot EXTREME_VALUE test on the synthetic build; the name cleaner over every name in the fixtures; warning-text tests.

**Demo.** `glint audit` · `glint smoke` · `curl -s localhost:8019/api/metrics | jq '.metrics[0].coverage'`

**Decisions to record** (`docs/decisions/WT-19.md`). Every sector override (one line each, citing the 10-K); every plausibility bound and its reason.

**Gotchas.** Overrides cite the company's own filing, never a vendor's sector. EXTREME_VALUE never changes a value.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-19 (data-trust).
Your brief: docs/worktrees/WT-19-data-trust.md. Read PLAN.md in full first; this brief is PLAN.md §5.2 / §9.2.
Hand-check every override against the 10-K. Real numbers need a human check (§8.2 rule 9).
```
