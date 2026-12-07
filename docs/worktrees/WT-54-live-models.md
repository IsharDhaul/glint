# WT-54 · live model layer and the first decision

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 11 | M–L | WT-21, WT-29, WT-32, WT-33, WT-47, WT-48 (all merged) | `wt54-live-models` | `worktree-wt54-live-models` | api 8054 / web 3054 |

**Goal.** Turn on the parts that need a model, on real data: write the pitch's sections, and run the first live agent-room debate so Ishar approves the paper fund's first decision. That decision starts the autonomy gate's 90-day clock (D8, `config/agents.yaml`), and it closes milestone M8 (`v0.3.0`).

**Owns.** the verbatim-quote exemption in `engine/glint/llm/grounding.py` (agreed with WT-21's rules: nothing else there changes), the ledger detail column in `engine/glint/fund/cli.py`, `engine/glint/pitch/` (its prompts and the written sections), `engine/tests/fixtures/llm/` (new recordings only), `web/src/app/pitches/`, `web/src/app/fund/room/`, `docs/decisions/WT-54.md`. Agent prompts in `engine/glint/agents/` only for fixes the live run proves are needed, each with a new prompt version.

**Reads / must not touch.** `PLAN.md` §2 (D3, D8, D13), §3, §4.5, §8; the WT-21, WT-32 and WT-33 briefs; `docs/decisions/WT-21.md`, `WT-32.md`, `WT-33.md`. Must not touch the gateway's grounding rules (apart from the quote exemption), the mandate checker (principle 11) or the ledger (principle 12).

**Money.** Needs `ANTHROPIC_API_KEY` in `.env`. The gateway suite is already recorded (#101). Budget for this worktree: $5 in total (the $1 per-run cap and the $50 monthly cap stay in force). Record the spend of every step in `docs/decisions/WT-54.md` from `glint llm usage`.

**Steps**

1. **Quote exemption first** (WT-30's hand-off to WT-21). A verbatim quote of the inputs is exempt from the verdict-phrase check; anything outside the quote is still checked. Without it, written pitch text that quotes a filing fails grounding twice. Tests: a planted verdict outside a quote is still rejected.
2. **Written pitch.** The sections WT-32 left empty (thesis, variant view, catalysts, risks, what would change our mind) through the gateway on the fund surface. Numbers only from the digest; sizing only from the limit checker; a section that fails grounding twice falls back to the plain view and says so (principle 10). Record a suite (`glint llm record pitch`), and show the words on the pitch canvas and in the PPTX.
3. **First live debate on the real build.** Back up first (`glint user backup`). With Ishar: `glint fund init` on the real build if no fund exists, then one `glint fund run` (or the room page) on a saved screen. **Stop when the debate reaches "Your decision" and hand over to Ishar.** Ishar approves or rejects in the UI; never approve on Ishar's behalf. Check that the fill lands at the next close, and that NAV, positions and the ledger show it and the chain verifies.
4. Fix what the live run shows on the room page: start a debate from the page, the server-sent event stream in place of 2-second polling (WT-48.md), the decision bar and the turn cards. Cache prompts across agent roles, not just within one (WT-33.md). Fill in `glint fund ledger`'s detail column for proposal and decision events (it prints nothing today). Then and record the live debate as a new suite so tests replay it.
5. Write the `v0.3.0` release notes; tag with Ishar's go after `make check` and `make eval-agents` pass.

**Done when**

- [ ] Quote exemption in, with its tests.
- [ ] Pitch suite and the live debate recorded; tests replay them with no network.
- [ ] Every number in a written section appears in the digest (the PPTX read-back test now covers prose).
- [ ] A pitch with no key still exports, sections marked empty.
- [ ] One real debate on the real build, decided by Ishar, with its fill, NAV and verified ledger chain shown in the PR.
- [ ] The date of the first approved decision recorded in `docs/decisions/WT-54.md` (the gate's day 0).
- [ ] Total spend under $5, itemised.
- [ ] `v0.3.0` tagged.

**Tests.** Replays of the new suites; grounding rejects a planted number in a pitch section; the room page renders the recorded live debate.

**Demo.** `/pitches/<id>` with written sections; `/fund/room/<id>` with the decision; `glint fund ledger --tail 5`.

**Decisions to record.** Prompt versions; spend per step; anything the live run changed.

**Gotchas.**
- Shorts can be pitched but the v1 fund won't act on them.
- A cold debate costs about $0.15–0.18; caching brings repeats to about $0.08 (WT-33).
- `data/user.sqlite` is real user data (principle 9): back up before the first write, never reset it.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-54 (live model layer and the first decision).
Your brief: docs/worktrees/WT-54-live-models.md. Read PLAN.md §2, §3, §4.5 and §8 first.
Budget $5 for this worktree. Back up user.sqlite before any write. Stop at "Your decision" and wait for Ishar.
```
