# WT-15 · deploy-schedule

> **Deferred by PLAN.md §9.2 (2 Dec 2026).** Kept for reference; revisit at the milestone named below.

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| deferred | L | a decision to share Glint | `wt15-deploy-schedule` | `worktree-wt15-deploy-schedule` | api 8015 / web 3015 |

**Goal.** **Rescoped into the "go public" worktree (PLAN.md §9.2, §9.3), only if Glint is shared:** accounts, payments, Postgres in place of SQLite, a business price-data licence, per-owner model budgets, hosting and legal review.

**Owns.** Defined when the worktree starts.

**Reads / must not touch.** `PLAN.md` (in full, especially §2 decisions, §3 principles, §4 architecture), `CLAUDE.md`, `docs/worktrees/README.md`. PLAN.md §9.3 and D14; SPEC §4.9.

**Stubs waiting for you.** None.

**Steps**

1. Check the price-data licence first (Massive Business, or another vendor's commercial licence).
2. Login and owners: `owner_id` already exists on every user row (D4).
3. Postgres in place of SQLite: the schema was written for it.
4. Per-owner budgets in place of the single cap; payments; hosting; legal advice on paid access to an AI paper fund (D3's line).

**Done when**

- [ ] Defined when the worktree starts.

**Tests.** Defined when the worktree starts.

**Demo.** —

**Decisions to record** (`docs/decisions/WT-15.md`). Everything; this worktree starts with a written plan.

**Gotchas.** Showing price data to other people needs a business data licence. Nothing is shared before that.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-15 (deploy-schedule).
Your brief: docs/worktrees/WT-15-deploy-schedule.md. Read PLAN.md in full first; this brief is PLAN.md §5.2 / §9.2.
Deferred until Ishar decides to share Glint. Start by writing the plan, not code.
```
