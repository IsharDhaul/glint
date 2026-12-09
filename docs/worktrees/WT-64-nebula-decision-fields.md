# WT-64 · nebula-decision-fields ★

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 14 | M | WT-54 (it owns the agent prompts until it merges) | `wt64-nebula-decision-fields` | `worktree-wt64-nebula-decision-fields` | api 8064 / web 3064 |

**Build with:** Fable 5.2, effort high (Opus 5.5 at xhigh if Fable usage is short). **Runtime model spend:** at most $3 (recordings, `make eval-agents`, one live debate).

**Goal.** Every proposal says what it expects and how it would know it's wrong: the probability that the thesis plays out, an upside and a downside, kill criteria, and the few unknowns that would change the call. "No action" becomes a normal answer, and code forces it when the case is weak.

**Owns.** `engine/glint/agents/roles.py`, `engine/glint/agents/prompts/room.md` (a new prompt version), the no-action path in `engine/glint/agents/debate.py` and `store.py`, the `abstain:` values in `config/agents.yaml`, `evals/agents/`, new recordings in `engine/tests/fixtures/llm/`, `docs/decisions/WT-64.md`. Contract changes through README §8.6 in a `CONTRACT:` PR first: optional fields on the turn models in `contracts/room.py`, `DebateStatus.NO_ACTION`, a `NO_ACTION` ledger event type, and a migration only if a field must be queryable (the scorecard reads `p_thesis`).

**Reads / must not touch.** `docs/nebula/NEBULA.md` (N3), the WT-33 and WT-54 briefs and decisions, `PLAN.md` §3 (principles 10–12), `engine/glint/llm/grounding.py`. Must not touch: the mandate checker, grounding rules, the ledger's existing events, `web/` (WT-60, WT-69).

**Steps**

1. **Contract.** Additive fields, the new status and event, through §8.6.
2. **Analyst answer.** Add, each labelled "your choice" (principle 10):
   - `p_thesis`: 0 to 1, the probability the thesis plays out by the review horizon.
   - `upside` and `downside`: fractions over the review horizon (downside negative).
   - `kill_criteria`: 1 to 3. Each is either an exit trigger in WT-26's grammar (code evaluates it) or a condition a filing would show, in words (the next review reads it).
   - `key_unknowns`: up to 3, each with the signal that would resolve it.
   Keep `conviction` for older rows and the scorecard's conviction view.
3. **No action.** The analyst may answer `no_action` with a reason: `MISSING_DATA`, `STALE_DATA`, `CONFLICTING_FILINGS`, `LOW_PROBABILITY`, `NO_NEW_EVIDENCE`. Code also turns any answer with `p_thesis` below `abstain.min_p_thesis` (start at 0.55) into no action, keeping the model's answer in the turn row (N3). A no-action debate ends after one turn and writes a `NO_ACTION` ledger event.
4. **Prompt.** Fixed order: what's new, thesis, valuation from the digest's figures, the strongest case against, then the answer. Facts come from claims; choices are labelled. New prompt version; risk and PM prompts read the new fields.
5. **Evals.** Add planted cases to `evals/agents/`: a weak case must abstain, missing data must abstain, a strong case must still propose. Record the suites; run `make eval-agents`.
6. **One live debate** on the real build, stopped at "Your decision" for Ishar, as WT-54 did. Back up `user.sqlite` first.

**Done when**

- [ ] The contract PR merged; every new field is optional for old rows.
- [ ] A `p_thesis` below the threshold yields no action whatever the prose says (test).
- [ ] Grounding treats `upside`, `downside` and `p_thesis` as the answer's own structured fields: prose may quote them, nothing else is invented (test with a planted number).
- [ ] `make eval-agents` passes the new cases; results and cost in the decisions file.
- [ ] One live debate shows the fields end to end; spend at most $3, itemised.

**Tests.** Schema validation (ranges, signs, counts); the forced no-action path; ledger event and turn rows; replayed suites.

**Demo.** `glint fund run` on the recorded suite; `glint fund ledger --tail 5` shows a `NO_ACTION` row.

**Decisions to record.** `min_p_thesis`, the reason codes, the prompt version, what changed in the risk and PM prompts.

**Gotchas.**
- `p_thesis` is Nebula's estimate, never a fact; every surface labels it.
- Old decisions have no `p_thesis`: the scorecard (WT-63) must handle null with a reason.
- Don't add debate rounds or agents (NEBULA.md §1).

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-64 (nebula-decision-fields).
Your brief: docs/worktrees/WT-64-nebula-decision-fields.md. Read docs/nebula/NEBULA.md and the WT-33 and WT-54 decisions first.
Contract PR first. Budget $3. Stop the live debate at "Your decision" and wait for Ishar.
```
