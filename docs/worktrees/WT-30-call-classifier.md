# WT-30 · call-classifier

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 8 | M | WT-21, WT-28 | `wt30-call-classifier` | `worktree-wt30-call-classifier` | api 8030 / web 3030 |

**Goal.** Label each analyst question as answered, partly answered or deflected, with the quote that shows it, and measure how well that works on fictional calls.

**Owns.** `engine/glint/calls/classifier.py` and its prompt, `engine/glint/calls/eval_cli.py`, `evals/calls/`, `docs/research/stress-validation.md`, `docs/decisions/WT-30.md`.

**Reads / must not touch.** `PLAN.md` (in full, especially §2 decisions, §3 principles, §4 architecture), `CLAUDE.md`, `docs/worktrees/README.md`. `contracts/calls.py` (`QuestionLabel`, `AnswerLabel`), WT-28's generator labels, the WT-21 gateway (fast role). Must not touch: the rest of `calls/`.

**Stubs waiting for you.** `glint calls eval` (`calls/eval_cli.py`, registered by WT-28's `calls/cli.py`); `StressRead.non_answer_rate` (null until now). WT-18 left stubs for this worktree: fill them in, never move them.

**Steps**

1. For each question-and-answer pair, the fast model returns a label and a span; the span must appear verbatim in the answer.
2. The non-answer rate joins the stress read.
3. Evaluation against the generator's labels plus 30 hand-written hard cases. `glint calls eval` prints precision and recall.
4. Write the validation study for real transcripts: data needed, return windows (1, 5 and 60 days) and the next filing's results, sector-matched baselines, a held-out final year, and the result that would let agents see the score.

**Done when**

- [ ] Precision and recall are recorded; target precision of 0.8 or better on "deflected".
- [ ] Spans are always verbatim (test).
- [ ] The study design exists. `agent_visible` stays false.

**Tests.** Replay recordings; verbatim-span test.

**Demo.** `glint calls eval` (manual, costs money)

**Decisions to record** (`docs/decisions/WT-30.md`). Prompt version; eval results with date and cost.

**Gotchas.** Evals cost money: run by hand, record results in the decisions file.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-30 (call-classifier).
Your brief: docs/worktrees/WT-30-call-classifier.md. Read PLAN.md in full first; this brief is PLAN.md §5.2 / §9.2.
`agent_visible` stays false. Record every eval run with its cost.
```
