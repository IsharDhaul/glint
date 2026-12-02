# WT-35 · autonomous

> **Gate before starting (D8):** at least 90 days since the first human-approved decision, and at least 20 decisions with a 30-day review. Both numbers live in `config/agents.yaml` (`autonomy_gate`).

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 10 | M | WT-33, WT-34, and the gate (D8) | `wt35-autonomous` | `worktree-wt35-autonomous` | api 8035 / web 3035 |

**Goal.** Let the agents run the paper fund on their own, with switches that stop them.

**Owns.** `engine/glint/agents/autonomy.py`; `engine/glint/api/routers/mode.py`; the kill switches in `engine/glint/fund/` (agreed with WT-26's owner); `scripts/launchd/` (the fund run after the refresh); the mode controls in `web/src/app/settings/`; `docs/decisions/WT-35.md`.

**Reads / must not touch.** `PLAN.md` (in full, especially §2 decisions, §3 principles, §4 architecture), `CLAUDE.md`, `docs/worktrees/README.md`. `config/agents.yaml` (`autonomy_gate`), `contracts/room.py` (`ModeRequest`, `ModeResponse`), the ledger. Must not touch: the debate protocol.

**Stubs waiting for you.** `PUT /api/room/mode` (`routers/mode.py`). WT-18 left stubs for this worktree: fill them in, never move them.

**Steps**

1. The gate, checked in code on every run.
2. Kill switches: one manual switch, plus automatic triggers (the drawdown brake, grounding failures above a daily rate, a build or prices older than N sessions, the budget reached). Each writes an event and returns the fund to human mode.
3. A scheduled run after the 09:15 refresh, with a macOS notification for each decision.
4. A daily digest on the dashboard.

**Done when**

- [ ] The gate blocks until it's met (replay-clock test).
- [ ] Each kill switch is tested.
- [ ] Seven days of autonomous runs on the paper fund, with logs.

**Tests.** Replay-clock gate test; one test per kill switch.

**Demo.** `curl -s -X PUT localhost:8035/api/room/mode -d '{"mode":"autonomous"}'` (refused until the gate is met)

**Decisions to record** (`docs/decisions/WT-35.md`). Kill-switch thresholds (in config); notification wording.

**Gotchas.** A −15% drawdown switches the fund back to human mode (D8). Paper only (principle 14).

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-35 (autonomous).
Your brief: docs/worktrees/WT-35-autonomous.md. Read PLAN.md in full first; this brief is PLAN.md §5.2 / §9.2.
Don't start until the gate is met. Every kill switch gets a test.
```
