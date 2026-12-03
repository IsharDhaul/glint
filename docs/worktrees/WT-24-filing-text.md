# WT-24 · filing-text

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 7 | M | WT-18 | `wt24-filing-text` | `worktree-wt24-filing-text` | api 8024 / web 3024 |

**Goal.** Read 10-K, 10-Q, 20-F and 40-F text into sections and excerpts with offsets, through the SEC gateway.

**Owns.** `engine/glint/filingtext/` (including `filingtext/cli.py`), trimmed filing fixtures (added through `glint fixtures`), tests, `docs/decisions/WT-24.md`.

**Reads / must not touch.** `PLAN.md` (in full, especially §2 decisions, §3 principles, §4 architecture), `CLAUDE.md`, `docs/worktrees/README.md`. `engine/glint/core/http.py` (the only SEC path), the submissions index in raw. Must not touch: `core/http.py` itself (contract change if needed).

**Stubs waiting for you.** `glint text TICKER` (`filingtext/cli.py`). `selectolax` is installed. WT-18 left stubs for this worktree: fill them in, never move them.

**Steps**

1. Find the primary document from the submissions index; fetch it through `core/http.py`; cache under `~/GlintData/raw/sec-text/<cik>/<accession>/`.
2. HTML to blocks, then Item sections: the longest occurrence beats the table of contents; a 20-F's Item 4.A folds into 4; with no Item headings, split by headings; a 40-F reads its EX-99 exhibits.
3. Extract the business one-liner (verbatim), risk-factor headings, customers at 10% or more, dated expiries, and keyword counts without known boilerplate.
4. The cache key carries an extractor version. CLI: `glint text AAPL`.

**Done when**

- [ ] Fixture tests pass for a 10-K (AAPL), an integrated 20-F (ASML), a 20-F with Items (TSM) and a 40-F.
- [ ] Every excerpt carries accession, section and character offsets, and the text at those offsets matches (test).
- [ ] No network outside `core/http.py` (test).

**Tests.** Trimmed real filings as fixtures; offset round-trip; a socket-blocked run.

**Demo.** `glint text AAPL` · `glint text TSM`

**Decisions to record** (`docs/decisions/WT-24.md`). Section heuristics; which 40-F exhibits count; extractor version scheme.

**Gotchas.** SEC: User-Agent with contact required; ≤ 8 req/s. Fixtures are added only through `glint fixtures`.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-24 (filing-text).
Your brief: docs/worktrees/WT-24-filing-text.md. Read PLAN.md in full first; this brief is PLAN.md §5.2 / §9.2.
Every excerpt is verbatim with offsets. No network outside core/http.py.
```
