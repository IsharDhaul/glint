# WT-52 · real-build pass and v0.2.0

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 11 | M | WT-40 to WT-51 (all merged); the v0.2.0 tag also needs WT-53 | `wt52-real-build` | `worktree-wt52-real-build` | api 8052 / web 3052 |

**Goal.** Check the Lamplight UI against a build of real SEC data, fix what the real numbers break, and tag `v0.2.0` (milestone M7, PLAN.md §6). Until now the new pages have run only in mock mode and on the synthetic build (docs/decisions/WT-50.md, 2026-12-07).

**Owns.** `engine/glint/smoke/` and `web/e2e/` real-build specs (from WT-09); `docs/release-notes.md`, `docs/known-limits.md` (from WT-11); display-only fixes in `web/src/` on every page **except** `web/src/app/research/[ticker]/`, `web/src/app/screener/[ticker]/` (WT-53) and `web/src/app/pitches/`, `web/src/app/fund/room/` (WT-54); `web/public/forest/` (the Fund canopy photo); `docs/STATUS.md`; `docs/decisions/WT-52.md`.

**Reads / must not touch.** `PLAN.md` §3, §6; `docs/design/HANDOFF.md` (the design source of truth, §7 "Done means"); `CLAUDE.md`; `docs/worktrees/README.md`. Must not touch any computation: a wrong *value* is reported to Ishar and handed to its owning worktree (README §8.4), never patched in the UI.

**Before you start.** The real build is in `data/current.json` (20261205T221429Z at the time of writing). If it is more than a week old, run `glint refresh` first (needs `GLINT_SEC_USER_AGENT`). Never write to `data/user.sqlite`: run the API against a copy (`GLINT_USER_DB=` a scratch path) so you can start a fund, save screens and make reports freely.

**Steps**

1. Run every route in real mode on the real build at 1440 and 390 wide: Home, Screener and detail, Research report and annual report, Pitches, Calls, Fund and agent room, Library, Saved, Presets, Metrics, Settings, Lab. Note each failed request, empty state, broken layout, extreme value and wrong label.
2. Sort the findings into a table in `docs/decisions/WT-52.md`: display bug (fix here, or hand to WT-53/54 if the page is theirs), data bug (owning engine worktree, report to Ishar), known limit (write it in `docs/known-limits.md`).
3. Fix the display bugs on the pages you own. Axe clean at 1440 and 390, keyboard-only flows, reduced motion showing final states (HANDOFF §7).
4. Choose the Fund page's canopy photo (HANDOFF §4 says "not chosen yet"), self-host it under 250 KB with credit in the footer.
5. Ask Ishar whether to keep the light theme (Assay). Record the answer; build nothing for it in this worktree.
6. Extend `glint smoke` with one check per new page's API (research, pitches, fund, room debates list, calls) on the real build.
7. Open items from earlier worktrees (audit of 7 Dec 2026):
   - Re-measure core coverage on the real build (83.8% at v0.1.0, against a 90% target) and state it in `docs/known-limits.md`.
   - Ask Ishar about the Nexus session that WT-11 deferred to v0.1.1 (WT-11.md); record the answer.
   - Run `glint calls synth` and `glint calls eval --save` so the shared raw folder has the classifier's labels (WT-30); costs about $0.07, ask first.
   - SPEC §4.5 still marks ROE and payout ratio n/m* for foreign filers, but the code computes them: fix the SPEC wording (WT-06.md).
   - Preset descriptions that read as verdicts ("red flags", "Good businesses at cheap prices": accruals-risk, dilution-watch, magic-formula): reword them as descriptions (principle 5).
   - An e2e test of the first run with no terminal: a preset, then a company, then "Start the paper fund".
8. Once WT-53 has merged: write `docs/release-notes.md` for v0.2.0, run `make check`, `glint smoke` and `make e2e`, and tag `v0.2.0` on the merge commit with Ishar's go.

**Done when**

- [ ] Every route loads on the real build with no failed API call (screenshots in the PR, before and after).
- [ ] Findings table in `docs/decisions/WT-52.md`, every row with an owner and a status.
- [ ] Axe clean at 1440 and 390 on every page you own.
- [ ] Canopy photo in, credited.
- [ ] `glint smoke` covers the new routes and passes on the real build.
- [ ] 2–3 figures on the research and fund pages checked by hand against the filing (README rule 9).
- [ ] `v0.2.0` tagged after WT-53, with release notes.

**Tests.** New smoke checks; Playwright real-build specs for the pages you touched.

**Demo.** `make dev` on the real build: open `/screener`, a company, its report, its pitch, then `/fund`.

**Decisions to record.** Every finding and where it went; the canopy photo; the Assay answer.

**Gotchas.**
- Real data has extremes the synthetic build doesn't (ROIC −17,919%, no ROIC on about 70% of the universe). Check charts and tiles with them.
- A value that looks wrong is a question for its owner, not a UI fix (principles 1, 3).
- The real user database has no fund yet. Keep it that way: WT-54 makes the first real decision.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-52 (real-build pass and v0.2.0).
Your brief: docs/worktrees/WT-52-real-build-pass.md. Read PLAN.md §3 and §6 and docs/design/HANDOFF.md first.
Never write to data/user.sqlite; hand value bugs to their owner; tag v0.2.0 only after WT-53 merges and Ishar says go.
```
