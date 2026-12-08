# WT-67 · nebula-theses-and-lessons

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 14 | M–L | WT-64, WT-66; and about 10 decisions with 30-day reviews (the first mature around 6 Jan 2027) | `wt67-nebula-theses-and-lessons` | `worktree-wt67-nebula-theses-and-lessons` | api 8067 / web 3067 |

**Build with:** Fable 5.2, effort high. **Runtime model spend:** at most $1 (recordings and one real reflection).

**Goal.** Nebula remembers what it believed about each company and learns from how its calls turned out, without carrying old transcripts forward. Each company gets a versioned thesis. A short list of lessons enters prompts only after Ishar approves it.

**Owns.** `engine/glint/memory/` (new), `glint fund thesis TICKER` and `glint fund lessons [list|approve|retire]` (in `memory/cli.py`, imported by the fund sub-app), the `lessons:` values in `config/agents.yaml`, the reflection prompt, new recordings, `engine/tests/memory/`, `docs/decisions/WT-67.md`. Contract changes through README §8.6: insert-only `theses` and `lessons` tables (migration), their API models and route stubs.

**Reads / must not touch.** `docs/nebula/NEBULA.md` (N5, N6, N8), `fund/reviews.py`, the scorecard's calibration function (WT-63), the WT-64 fields. Must not touch: the debate order, the mandate checker, the ledger's existing events, `llm/`.

**Steps**

1. **Contract.** `theses` and `lessons`, insert-only (triggers reject UPDATE and DELETE, as for every insert-only table); approval, retirement and expiry are new rows.
2. **Thesis versions.** Code writes one from each analyst answer that passes grounding: the thesis, kill criteria, key unknowns, `p_thesis`, ranges, cited claim keys and evidence ids. The next debate or review on that company reads the latest version in place of the earlier turns' text (N5).
3. **Weekly reflection.** One reasoning call (`models.by_purpose.reflection` once WT-68 lands; Sonnet 5.5 until then) reads matured reviews: the 30- and 90-day returns against SPY computed in code, each decision's `p_thesis` and kill criteria, and the Brier score from WT-63. It proposes up to `lessons.max_proposed` lessons, each of the form "when X, we did Y; it turned out Z" and each citing at least `lessons.min_decisions` (start at 3) matured decision ids. Code drops any lesson whose ids don't exist, haven't matured or are too few.
4. **Approval (N6).** A proposed lesson is inactive. `glint fund lessons approve ID` activates it for `lessons.expiry_days` (start at 90). Active lessons, at most 10 and under 1,000 tokens, go into the analyst's and PM's inputs under one fixed heading.
5. **Drift guard.** A test asserts that no prompt contains stored turn prose and that a proposed, retired or expired lesson never reaches a prompt.

**Done when**

- [ ] Insert-only enforced by trigger (tests).
- [ ] A review reads the latest thesis version; earlier prose is absent (test).
- [ ] Lessons citing too few or immature decisions are dropped (test).
- [ ] One real reflection on real reviews, its proposals listed in the PR, spend at most $1.
- [ ] Only approved, unexpired lessons reach a prompt (test).

**Tests.** Migration; thesis versioning; reflection with a recorded suite; approval and expiry on a replay clock; the drift guard.

**Demo.** `glint fund thesis ADBE`; `glint fund lessons list`

**Decisions to record.** `max_proposed`, `min_decisions`, `expiry_days`; what the reflection reads; prompt version.

**Gotchas.**
- Few matured decisions means few lessons, or none. That is correct, not a bug.
- A lesson is advice to the agents, never a limit: limits stay in the mandate (principle 11).

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-67 (nebula-theses-and-lessons).
Your brief: docs/worktrees/WT-67-nebula-theses-and-lessons.md. Read docs/nebula/NEBULA.md (N5, N6) first.
Contract PR first. Nothing enters a prompt without Ishar's approval. Budget $1.
```
