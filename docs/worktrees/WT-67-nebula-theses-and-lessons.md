# WT-67 · nebula-theses-and-lessons

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 14 | M–L | WT-64, WT-66; and about 10 decisions with 30-day reviews (the first mature around 6 Jan 2027) | `wt67-nebula-theses-and-lessons` | `worktree-wt67-nebula-theses-and-lessons` | api 8067 / web 3067 |

**Build with:** Fable 5.2, effort high. **Runtime model spend:** at most $1 (recordings and one real reflection).

**Goal.** Nebula remembers what it believed about each company and learns from how its calls turned out, without carrying old transcripts forward. Each company gets a versioned thesis. A short list of lessons enters prompts only after Ishar approves it.

**Owns.** `engine/glint/memory/` (new), `glint fund thesis TICKER` and `glint fund lessons [list|approve|retire]` (in `memory/cli.py`, imported by the fund sub-app), the `lessons:` values in `config/agents.yaml`, the reflection prompt, new recordings, `engine/tests/memory/`, `docs/decisions/WT-67.md`; on the web, the lessons queue at `/fund/lessons` (WT-69's step 4, left out until this worktree's API exists), its component in `web/src/components/nebula/`, its mock and its tests. Contract changes through README §8.6: insert-only `theses` and `lessons` tables (migration), their API models and route stubs.

**Reads / must not touch.** `docs/nebula/NEBULA.md` (N5, N6, N8), `fund/reviews.py`, the scorecard's calibration function (WT-63), the WT-64 fields. Must not touch: the debate order, the mandate checker, the ledger's existing events, `llm/` (call it through the gateway, `Work` and `BatchRun` as WT-68 left them), the `/fund` and `/fund/room` pages beyond one link to the queue.

**Steps**

1. **Contract.** `theses` and `lessons`, insert-only (triggers reject UPDATE and DELETE, as for every insert-only table); approval, retirement and expiry are new rows.
2. **Thesis versions.** Code writes one from each analyst answer that passes grounding: the thesis, kill criteria, key unknowns, `p_thesis`, ranges, cited claim keys and evidence ids. The next debate or review on that company reads the latest version in place of the earlier turns' text (N5).
3. **Weekly reflection.** One reasoning call (`models.by_purpose.reflection`, WT-68) reads matured reviews: the 30- and 90-day returns against SPY computed in code, each decision's `p_thesis` and kill criteria, and the Brier score from WT-63. It proposes up to `lessons.max_proposed` lessons, each of the form "when X, we did Y; it turned out Z" and each citing at least `lessons.min_decisions` (start at 3) matured decision ids. Code drops any lesson whose ids don't exist, haven't matured or are too few. The call passes `Work.REFLECTION`, so the spend ladder can hold it back (with its reason, one event); when the reflection runs on a schedule it goes inside a `BatchRun` at the batch price, and when a person runs it, live (WT-68's follow-up, docs/decisions/WT-68.md lines 30 and 52; #198 did the same for guidance labels). The ladder is asked (`gateway.hold(Work.REFLECTION, purpose="reflection", run_id=…)`) before the prompt is built, so a held reflection sends nothing and proposes no lesson, and none is guessed. A batch not back by `batch.deadline` is asked live. What starts the weekly run (a flag on the morning job, its own command or a day of the week) is WT-67's choice, recorded in decisions/WT-67.md.
4. **Approval (N6).** A proposed lesson is inactive. `glint fund lessons approve ID` activates it for `lessons.expiry_days` (start at 90). Active lessons, at most 10 and under 1,000 tokens, go into the analyst's and PM's inputs under one fixed heading.
5. **Lessons queue (web).** `/fund/lessons`, as WT-69's brief step 4 drew it: proposed lessons with the decisions each cites (links to their ledger rows), Approve and Retire, expiry dates, and active lessons with the days left. Approval is a deliberate action with a confirm and writes the same row as `glint fund lessons approve`. One link from `/fund`. An empty queue says why (no matured decisions yet). Dune tokens only.
6. **Drift guard.** A test asserts that no prompt contains stored turn prose and that a proposed, retired or expired lesson never reaches a prompt.

**Done when**

- [ ] Insert-only enforced by trigger (tests).
- [ ] A review reads the latest thesis version; earlier prose is absent (test).
- [ ] Lessons citing too few or immature decisions are dropped (test).
- [ ] One real reflection on real reviews, its proposals listed in the PR, spend at most $1.
- [ ] Only approved, unexpired lessons reach a prompt (test).
- [ ] The reflection passes `Work.REFLECTION`; a scheduled run goes through a batch, a person's run goes live, and the ladder's hold shows its reason (tests).
- [ ] `/fund/lessons`: approve and retire with a confirm, the empty state, links to ledger rows (component tests and one e2e on mock mode); WT-69's e2e that expects nothing there (`web/e2e/nebula.spec.ts`, "there is no lessons queue until WT-67") is updated.

**Tests.** Migration; thesis versioning; reflection with a recorded suite; approval and expiry on a replay clock; the reflection's Work and batch path; the drift guard; the lessons queue (component and e2e).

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
The reflection passes Work.REFLECTION and batches when scheduled; the lessons queue at /fund/lessons is yours (WT-69 step 4).
```
