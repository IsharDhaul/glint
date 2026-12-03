# WT-32 · pitch

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 9 | M | WT-22, WT-29 | `wt32-pitch` | `worktree-wt32-pitch` | api 8032 / web 3032 |

**Goal.** Turn a research report into a long or short pitch, and export it.

**Owns.** `engine/glint/pitch/` with its prompts (including `pitch/cli.py`), `engine/glint/api/routers/pitches.py`, `web/src/app/pitches/`, `docs/decisions/WT-32.md`.

**Reads / must not touch.** `PLAN.md` (in full, especially §2 decisions, §3 principles, §4 architecture), `CLAUDE.md`, `docs/worktrees/README.md`. `contracts/pitch.py`, the `pitches` table, WT-29's digest, WT-22's `check`. Must not touch: the digest builder.

**Stubs waiting for you.** `glint pitch` (`pitch/cli.py`); `POST /api/pitches`, `GET /api/pitches/{id}`, `GET /api/pitches/{id}/deck.pptx`. `python-pptx` is installed. WT-18 left stubs for this worktree: fill them in, never move them.

**Steps**

1. Sections: thesis, variant view, valuation, catalysts, risks, what would change our mind, sizing.
2. Prose through the gateway on the fund surface (a pitch takes a side). Numbers come only from the digest. Sizing comes from the limit checker, never the model.
3. Exports: PPTX in the Assay theme (python-pptx), and a print layout for PDF.
4. CLI: `glint pitch ADBE --long --pptx out.pptx`.

**Done when**

- [ ] Every number in the PPTX appears in the digest (a test reads the file back).
- [ ] Short pitches export; the v1 fund refuses to act on them (test).
- [ ] Export works without a model, with the prose sections marked empty.

**Tests.** Read-back test of the PPTX; short-pitch refusal; no-model export.

**Demo.** `glint pitch ADBE --long --pptx /tmp/adbe.pptx`

**Decisions to record** (`docs/decisions/WT-32.md`). Slide layout; how numbers are formatted (WT-21's formatter).

**Gotchas.** A deck is an export of the digest (D13), so deck and report can't disagree.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-32 (pitch).
Your brief: docs/worktrees/WT-32-pitch.md. Read PLAN.md in full first; this brief is PLAN.md §5.2 / §9.2.
Numbers only from the digest; sizing only from the limit checker.
```
