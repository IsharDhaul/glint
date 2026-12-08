# WT-61 · hide-calls

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 13 | S | — | `wt61-hide-calls` | `worktree-wt61-hide-calls` | api 8061 / web 3061 |

**Goal.** The call reader is out of the product for now and comes back with one flag. Nothing is deleted.

**Owns.** `web/src/lib/features.ts` (new), the Calls entry in `web/src/components/layout/nav.ts` and `CommandPalette.tsx`, the gate in `web/src/app/calls/`, links to calls in `components/library/`, `components/lab/` and `components/home/Home.tsx` (the call-reader section only), `web/e2e/calls.spec.ts` and a new `no-calls.spec.ts`, the Calls rows in `docs/STATUS.md` and `docs/known-limits.md`, `docs/decisions/WT-61.md`.

**Reads / must not touch.** `docs/design/DUNE.md` D8. Must not touch: `engine/` (the `glint calls` commands, `/api/calls` routes and the classifier stay as they are), `web/src/components/calls/` beyond the gate.

**Steps**

1. `features.ts`: `calls` is on only when `NEXT_PUBLIC_GLINT_CALLS=1`. Default off, in mock mode too.
2. Off: no Calls item in the top bar or the command palette; no link from Library, Lab or Home; `/calls` and `/calls/[id]` return the standard not-found page; the `c` shortcut for calls is unbound.
3. On: everything behaves as it does today.
4. Home: remove the call-reader section and any copy that names calls (Spark's line becomes "Turns a sentence into a screen.").
5. Tests: the existing calls e2e runs with the flag on. `no-calls.spec.ts` crawls every route with the flag off and fails on any link to `/calls` or the word "Calls" in navigation.
6. Docs: mark WT-55 step 3 (Calls) as deferred until the flag returns; note the flag in `README` under environment variables.

**Done when**

- [ ] With the flag off, no route links to calls and `/calls` is not found.
- [ ] With the flag on, `calls.spec.ts` passes unchanged.
- [ ] `make check` and `make e2e` green in both settings.

**Tests.** As step 5.

**Demo.** `make dev-web` with and without `NEXT_PUBLIC_GLINT_CALLS=1`.

**Decisions to record** (`docs/decisions/WT-61.md`). Not found rather than a redirect, and why; what would bring the feature back.

**Gotchas.** Principle 13 still holds while hidden: fictional transcripts stay labelled and can never attach to a real company. If WT-59 merges first, the Home section is already gone: skip step 4.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-61 (hide-calls).
Your brief: docs/worktrees/WT-61-hide-calls.md. Read docs/design/DUNE.md and docs/design/MOTION.md in full first.
Hide, do not delete. The engine is out of scope.
```
