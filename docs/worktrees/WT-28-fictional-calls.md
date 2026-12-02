# WT-28 · fictional-calls

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 7 | M | WT-18 | `wt28-fictional-calls` | `worktree-wt28-fictional-calls` | api 8028 / web 3028 |

**Goal.** Transcripts in the shape a vendor would deliver, a generator for fictional ones, and the stress features that need no model.

**Owns.** `engine/glint/calls/` except `classifier.py` and `eval_cli.py` (including `calls/cli.py`), `engine/glint/api/routers/calls.py`, values in `config/stress.yaml` and `config/lexicons/`, tests and fixtures, `docs/decisions/WT-28.md`.

**Reads / must not touch.** `PLAN.md` (in full, especially §2 decisions, §3 principles, §4 architecture), `CLAUDE.md`, `docs/worktrees/README.md`. `contracts/calls.py`, `contracts/config.py` (`StressConfig`, `Lexicon`), the `stress_reads` table (its CHECKs already refuse a fictional read with a CIK). Must not touch: `calls/classifier.py`, `calls/eval_cli.py` (WT-30).

**Stubs waiting for you.** `glint calls synth`, `glint calls read` (`calls/cli.py`); `/api/calls`, `/api/calls/{id}`, `/api/calls/{id}/stress`; empty lexicons and `features: {}`. WT-18 left stubs for this worktree: fill them in, never move them.

**Steps**

1. Transcript model: call details, participants (name, role, management or analyst) and segments (prepared or Q&A, speaker, text, order).
2. Generator, built from code templates with no model: twelve fictional companies, eight quarterly calls each. It plants hedging, deflected questions and a tone shift in a chosen quarter, and stores the true labels beside each call. Deterministic by seed.
3. Lexicons: our own lists. If we ever want the Loughran–McDonald lists, check their licence first, especially for a paid version.
4. Features: rates per 1,000 words by section; Q&A minus prepared remarks; a percentile against the company's own earlier calls (at least four, otherwise "not enough history").
5. A stress read with evidence spans and a detector version. CLI: `glint calls synth --seed 7`, `glint calls read fict-03-2026q3`.

**Done when**

- [ ] The same seed gives the same bytes.
- [ ] Features recover the planted rates within tolerance.
- [ ] Every rule in PLAN.md §4.6 has a test.

**Tests.** Determinism; planted-rate recovery; §4.6: fictional names never match SEC names or tickers, never attach to a CIK, never render on a real company's page (API side).

**Demo.** `glint calls synth --seed 7` · `glint calls read fict-03-2026q3` · `curl -s localhost:8028/api/calls`

**Decisions to record** (`docs/decisions/WT-28.md`). Lexicon sources (our own); feature list; tolerance for planted rates.

**Gotchas.** Fiction is labelled and stays fictional (principle 13). `agent_visible` stays false (D9).

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-28 (fictional-calls).
Your brief: docs/worktrees/WT-28-fictional-calls.md. Read PLAN.md in full first; this brief is PLAN.md §5.2 / §9.2.
No model in this worktree. Every §4.6 rule gets a test.
```
