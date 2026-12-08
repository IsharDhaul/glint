# WT-60 · agent-room-session

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 13 | L | WT-57 (WT-58 for the working state; a no-op until it merges) | `wt60-agent-room-session` | `worktree-wt60-agent-room-session` | api 8060 / web 3060 |

**Goal.** The agent room reads like an agent session: one transcript you can follow top to bottom, the tools each agent used shown as rows you can open, a plan beside it, and your decision where a message box would be.

**Owns.** `web/src/app/fund/room/`, `web/src/components/room/`, the room mock handlers, `web/e2e/room.spec.ts`, `docs/decisions/WT-60.md`.

**Reads / must not touch.** The Agent room artboard (content), `contracts/room.py` and the existing hooks (shape of proposals, turns, checks, decisions, events), `docs/design/MOTION.md` §9. No contract changes: everything here is already in the API. Must not touch: `engine/`, `/fund` (WT-55), `components/sky/`.

**Layout**

```
┌ Debates ─────┐┌ Should the fund buy Adobe? ───────────────┐┌ Plan ──────────────┐
│ Today        ││ From screen: Quality compounders          ││ ✓ Analyst proposes │
│ ● Adobe      ││                                           ││ ✓ Limit check      │
│   Upwork     ││ ✦ Analyst                         09:31   ││ ✓ Risk manager     │
│ 3 Dec        ││   Buy Adobe at 4.0% of the fund. …        ││ ✓ Analyst revises  │
│   Kinross    ││   ▸ Read research report v3 · 6 claims    ││ ✓ Limit check      │
│              ││   ▸ Grounded · 6 of 6 figures traced      ││ ✓ Portfolio manager│
│              ││ ◆ Mandate check                           ││ ○ Your decision    │
│              ││   4.0% lifts Technology to 34.5%, over    │├ Mandate after ─────┤
│              ││   the 33% limit. Largest that passes 2.5% ││ gauges             │
│              ││ ✦ Risk manager                    09:31   │├ Sources ───────────┤
│              ││   …                                       ││ report v3, 10-K    │
│              │├───────────────────────────────────────────┤├ Run ───────────────┤
│              ││ Size [2.5%▾]  Reason (optional)  Reject  Approve 2.5% ││ 41 s · $0.15 │
└──────────────┘└───────────────────────────────────────────┘└────────────────────┘
```

**Steps**

1. **Three panes.** Debates list (grouped by day, status dot, resizable, collapses under 1100 px), transcript (760 px measure, centred), side panel (Plan, Mandate after this trade, Sources, Run). `react-resizable-panels` is already installed.
2. **Transcript.** The opening line is the question and where it came from. Each turn is a message: role mark and name, time, the text at reading size, then its tool rows.
3. **Tool rows.** One collapsed row per thing the agent did, built from the turn's stored inputs and checks: "Read research report v3 · 6 claims", "Correlation with book · 0.41", "Grounded · 6 of 6 figures traced". Opening a row shows the inputs (claims with their accession links, the numbers checked). A mandate check is its own full-width row in the flow, not inside a turn. A withheld turn shows as a row that says a figure could not be traced, and the debate stops there (principle 10).
4. **Plan.** The fixed order of play as a checklist that ticks as events arrive. The current step shows a working mark; steps skipped (no revision) show as skipped, not missing.
5. **Between turns.** While waiting for the next event: a single line, "Risk manager is reading…", and `setWork('streaming')` on the transcript frame. The server sends whole turns (D21), so a turn appears whole and fades in over `base`. Do not fake token-by-token typing.
6. **Decision.** Docked at the bottom where a message box would sit: size (any value up to the checked maximum), an optional reason, Reject, and one primary "Approve 2.5%". After the decision, a receipt message joins the transcript ("Approved 2.5%. Fills at the next close.") with a link to the ledger row. The final limit check at decision time shows as its own row (principle 11).
7. **Replay.** A recorded debate plays turn by turn with play, pause, skip and 1x or 2x. It keeps its "Illustrative replay" label in mock mode.
8. **Keys.** `j` / `k` between turns, `e` opens or closes all tool rows, `a` approve, `r` reject (with the existing confirm), `[` and `]` between debates. Listed in the shortcuts help.
9. **Empty and error states.** No debates yet: say what starts one (`glint fund run`, or the button from WT-50). Stream dropped: say so and offer "Reconnect"; never show a half turn.

**Done when**

- [ ] The recorded debate replays end to end: every turn, both mandate checks, the decision bar, the receipt.
- [ ] Every figure in a turn is reachable from a tool row down to its accession.
- [ ] Approve and reject work by keyboard alone; focus returns to the transcript.
- [ ] A withheld turn renders as withheld and stops the debate (planted in the mock).
- [ ] axe clean at 1440 and 390; reduced motion shows turns without fades.
- [ ] Nothing imitates another product's marks or colours: Dune tokens and Glint's own star mark only.

**Tests.** Component tests for tool-row building from a turn's inputs; plan state from an event list (including a skipped revision and a withheld turn). e2e: replay, approve, reject, keyboard path, reconnect.

**Demo.** `make dev` in mock mode, `/fund/room`, open the Adobe debate, press play.

**Decisions to record** (`docs/decisions/WT-60.md`). Which stored inputs become which tool rows; pane widths and the collapse point; replay speeds.

**Gotchas.** Agents never see a stress score (D9), so no tool row may show one. Limits are checked again at decision time: show that check even when it passes. Autonomous mode (WT-35) is not reachable; do not add a mode switch.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-60 (agent-room-session).
Your brief: docs/worktrees/WT-60-agent-room-session.md. Read docs/design/DUNE.md and docs/design/MOTION.md in full first.
It is a session transcript, not a chat: the only thing the person types is a reason.
```
