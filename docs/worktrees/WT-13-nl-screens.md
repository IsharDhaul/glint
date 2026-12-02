# WT-13 · nl-screens

> **Deferred by PLAN.md §9.2 (2 Dec 2026).** Kept for reference; revisit at the milestone named below.

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| deferred (after M7) | M | WT-21, M7 | `wt13-nl-screens` | `worktree-wt13-nl-screens` | api 8013 / web 3013 |

**Goal.** Natural-language screens: a sentence becomes a draft Screen JSON that the user confirms. Unchanged in purpose; it now goes through the WT-21 gateway on the **tool surface** (no company numbers sent to the model at all).

**Owns.** `engine/glint/api/routers/nl.py`, its prompt under `engine/glint/llm/prompts/` (agreed with WT-21's owner), the NL entry in the web screener, tests, `docs/decisions/WT-13.md`.

**Reads / must not touch.** `PLAN.md` (in full, especially §2 decisions, §3 principles, §4 architecture), `CLAUDE.md`, `docs/worktrees/README.md`. `engine/glint/llm/` (WT-21), `engine/glint/contracts/screen.py`, the registry. Must not touch: the gateway's internals.

**Stubs waiting for you.** `POST /api/nl-screen` (`routers/nl.py`, from WT-00). WT-18 left stubs for this worktree: fill them in, never move them.

**Steps**

1. Prompt: the registry's metric ids, units and comparators, and the DSL schema. No company data.
2. Call through `llm.complete(..., surface=tool)`; validate the answer as a `Screen`; one retry with the validation error.
3. Return the draft with a plain explanation of every filter; never run it automatically.
4. Web: a text box that fills the filter builder with the draft, for the user to confirm.

**Done when**

- [ ] Ten recorded prompts produce valid screens (replay tests).
- [ ] No request body to the model contains a ticker, a company name or a number from a build (test).
- [ ] A draft is never run until the user confirms (e2e).

**Tests.** Replay recordings only; a schema-violation answer is retried once, then reported.

**Demo.** `curl -s -X POST localhost:8013/api/nl-screen -d '{"prompt":"profitable small caps with net cash"}'`

**Decisions to record** (`docs/decisions/WT-13.md`). Which registry fields go in the prompt; how ambiguity is reported.

**Gotchas.** Start only after M7 (PLAN.md §9.2).

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-13 (nl-screens).
Your brief: docs/worktrees/WT-13-nl-screens.md. Read PLAN.md in full first; this brief is PLAN.md §5.2 / §9.2.
Deferred until after M7. Use the WT-21 gateway on the tool surface: no company numbers reach the model.
```
