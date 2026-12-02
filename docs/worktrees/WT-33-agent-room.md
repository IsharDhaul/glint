# WT-33 · agent-room ★

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 9 | L | WT-21, WT-22, WT-26, WT-29 | `wt33-agent-room` | `worktree-wt33-agent-room` | api 8033 / web 3033 |

**Goal.** An analyst, a risk manager and a PM debate each proposal under the mandate. You approve or reject. Approved trades fill at the next close.

**Owns.** `engine/glint/agents/` with its prompts (including `agents/cli.py`, `glint fund run`), `engine/glint/api/routers/room.py`, `evals/agents/`, `make eval-agents` (Makefile line, agreed in the PR), `docs/decisions/WT-33.md`.

**Reads / must not touch.** `PLAN.md` (in full, especially §2 decisions, §3 principles, §4 architecture), `CLAUDE.md`, `docs/worktrees/README.md`. `contracts/room.py`, the proposal, turn, check and decision tables, WT-21's gateway, WT-22's `check`, WT-26's broker and ledger, WT-29's digest, `config/agents.yaml`. Must not touch: `agents/autonomy.py` (WT-35), `routers/mode.py`.

**Stubs waiting for you.** `glint fund run` (`agents/cli.py`); `/api/room/proposals`, `/api/room/debates[/{id}]`, `/api/room/debates/{id}/events` (SSE), `/api/room/decisions/{id}`; `config/agents.yaml` with `max_turns` and `max_proposals_per_day` null to set. WT-18 left stubs for this worktree: fill them in, never move them.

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

**Tests.** Replay recordings end to end; planted breaches; withheld-turn path.

**Demo.** `glint fund run` · `curl -N localhost:8033/api/room/debates/<id>/events`

**Decisions to record** (`docs/decisions/WT-33.md`). `max_turns`, `max_proposals_per_day`; prompt versions; eval results with cost.

**Gotchas.** Agents never see a stress score (D9). Limits are checked again at decision time (principle 11).

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-33 (agent-room).
Your brief: docs/worktrees/WT-33-agent-room.md. Read PLAN.md in full first; this brief is PLAN.md §5.2 / §9.2.
The limit checker, not the model, sizes every trade. Every turn is grounded before it's shown.
```
