# WT-29 · research ★

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 8 | L | WT-19, WT-21, WT-24, WT-25 | `wt29-research` | `worktree-wt29-research` | api 8029 / web 3029 |

**Goal.** Type a ticker and get a report where every number has a source and a timestamp.

**Owns.** `engine/glint/research/` with its prompts (including `research/cli.py`), `engine/glint/api/routers/research.py`, tests, `docs/decisions/WT-29.md`.

**Reads / must not touch.** `PLAN.md` (in full, especially §2 decisions, §3 principles, §4 architecture), `CLAUDE.md`, `docs/worktrees/README.md`. `contracts/research.py`, `research_reports` and `claims` tables, the WT-21 gateway, WT-24's excerpts, WT-25's valuation. Must not touch: those packages' internals.

**Stubs waiting for you.** `glint research` (`research/cli.py`); `GET|POST /api/research/{ticker}`, `GET /api/research/reports/{id}`. WT-18 left stubs for this worktree: fill them in, never move them.

**Steps**

1. Digest, a pure function (Taproot's idea): company, key figures, history, flags, valuation (comps and a base-case DCF), filing excerpts. The page, the deck and the agents all read it.
2. Claims: every figure in the digest becomes a claim with value, unit, source, period, accession, filed date and build id.
3. Narrative per section through the gateway, on the research surface: business; industry and peers; numbers; valuation; bull case; bear case; key risks; catalysts (dated items from filings, and the next SEC filing deadline, only).
4. A plain report when the model is unavailable or the budget is spent, saying which.
5. Reports stored as immutable versions (build, accessions, prompt version). API and CLI: `glint research ADBE [--no-llm]`.

**Done when**

- [ ] Every number in a stored report resolves to a claim (test).
- [ ] Without an API key the report renders in full apart from the narrative, and says why.
- [ ] Three reports are hand-checked against their filings, with the checks in the PR.
- [ ] Cost per report is logged; expect about $0.13.

**Tests.** Replay recordings; the every-number-is-a-claim test; the no-key path.

**Demo.** `glint research ADBE --no-llm` · `glint research ADBE`

**Decisions to record** (`docs/decisions/WT-29.md`). Digest shape and version; section prompts and versions.

**Gotchas.** Research asks questions (principle 5): verdict phrases are rejected on this surface.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-29 (research).
Your brief: docs/worktrees/WT-29-research.md. Read PLAN.md in full first; this brief is PLAN.md §5.2 / §9.2.
Hand-check three reports against their filings. Every number resolves to a claim.
```
