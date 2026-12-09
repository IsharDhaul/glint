# WT-66 · nebula-holding-reviews ★

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 14 | L | WT-64, WT-65 | `wt66-nebula-holding-reviews` | `worktree-wt66-nebula-holding-reviews` | api 8066 / web 3066 |

**Build with:** Fable 5.2, effort high (Opus 5.5 at xhigh if Fable usage is short). **Runtime model spend:** at most $3 (recordings, evals, a week of live reviews).

**Goal.** Nebula keeps watching what it owns. Each holding is reviewed on a schedule and whenever something happens. "Hold" is the expected answer, and a trade needs evidence that is new since the last review.

**Owns.** Candidate sources in `engine/glint/agents/runner.py`, the review inputs in `engine/glint/agents/inputs.py`, the review path in `debate.py` and `roles.py`, `glint fund review` (in `agents/cli.py`, the module `fund run` already imports), the `reviews:` values in `config/agents.yaml`, `evals/agents/` (new cases), new recordings, `docs/decisions/WT-66.md`. Contract changes through README §8.6: a `review` debate kind, a `REVIEW` ledger event, the trigger list on a debate.

**Reads / must not touch.** `docs/nebula/NEBULA.md` (N4, N5), `engine/glint/evidence/` (WT-65), the WT-64 fields, `fund/reviews.py` (exit-trigger grammar), `fund/limits.py`. Must not touch: the mandate checker, `scripts/launchd/` (WT-35 schedules the review), `llm/` (WT-68), `web/`.

**Steps**

1. **Triggers, in code, each session.** A holding is due for review when any of these holds; each threshold lives in config:
   - its last review is `reviews.every_days` old (start at 7);
   - an evidence item became available since its last review (WT-65's availability rule);
   - its close moved more than `reviews.move_sigma` (start at 2) standard deviations of its last 60 sessions' daily returns;
   - an exit trigger is within `reviews.trigger_near` of firing;
   - the fund is within `reviews.brake_near` of the drawdown brake.
   Store the reasons on the debate.
2. **Regime signal, in code.** SPY against its 200-session average, and SPY's 20-session realised volatility as a percentile of the last three years. Shown to the analyst and the PM as figures, never as a verdict.
3. **Review debate.** The analyst reads: the holding and its weight, the last decision with its `p_thesis`, ranges, kill criteria and key unknowns (WT-64), the evidence items since the last review, the regime figures, and outcome reviews so far. It answers hold, trim, sell or add.
   - **Hold** ends the debate after one turn: no risk or PM turn, and a `REVIEW` event in the ledger.
   - **Trim, sell or add** continues through the usual checks: limit check, risk, revision, PM, you, final check, fill at the next close.
4. **No new evidence, no trade (N4).** A trade answer that cites neither an evidence item nor a claim newer than the last review becomes a hold with reason `NO_NEW_EVIDENCE`. The model's answer stays in the turn row.
5. **Inputs carry structure, not transcripts (N5).** Earlier turns' prose never enters a prompt. A test checks that no prompt contains a stored turn's text.
6. **Caps.** At most `reviews.max_per_session` reviews a session, triggered names first; names with no trigger and no due date cost nothing. `glint fund review [--dry-run]` lists what is due and why, without calling a model.

**Done when**

- [ ] Replay-scenario tests: each trigger fires on its planted case and not otherwise.
- [ ] A hold costs one turn and writes one `REVIEW` event; a trade reaches "Your decision" with every check (tests).
- [ ] The no-new-evidence rule and the no-transcript rule have tests.
- [ ] Evals: a holding with a fired kill criterion proposes a trim or sell; a quiet holding holds.
- [ ] One week of live reviews on the real fund, spend itemised and at most $3.

**Tests.** Triggers; hold path; trade path; N4; N5; caps; `--dry-run` calls no model.

**Demo.** `glint fund review --dry-run`; `glint fund review`; `glint fund ledger --tail 10`

**Decisions to record.** Trigger thresholds; the regime figures; review caps; prompt version.

**Gotchas.**
- Limits are checked at proposal and again at decision time, for sells and trims too (principle 11).
- Agents never see a stress score (D9).
- A weekly review of 15 holdings that mostly hold costs about $0.30 to $0.60 at list prices; check against `glint llm usage`.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-66 (nebula-holding-reviews).
Your brief: docs/worktrees/WT-66-nebula-holding-reviews.md. Read docs/nebula/NEBULA.md, the WT-33, WT-64 and WT-65 decisions first.
Hold is the default. Budget $3. Stop any trade at "Your decision" and wait for Ishar.
```
