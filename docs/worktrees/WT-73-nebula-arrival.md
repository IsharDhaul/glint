# WT-73 · nebula-arrival

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 15 | M | WT-72 | `wt73-nebula-arrival` | `worktree-wt73-nebula-arrival` | api 8073 / web 3073 |

**Goal.** Start typing in Home's bar and you arrive at `/nebula` with your words in the composer: the bar glides to its place, and the sky turns once round it like a galaxy. No keystroke is lost.

**Owns.** `web/src/components/home/AskBar.tsx`, `web/src/lib/nebula/draft.ts`, in `web/src/components/sky/`: a new `draw/swirl.ts`, the effect's hook in `engine.ts`, `frame.ts` and `SkyProvider.tsx`, the same-shell rule in `SkyPage.tsx`, the arrival's rules in `sky.css`; the `<ViewTransition>` wrappers round the bar on Home and on `/nebula`; `web/e2e/home.spec.ts` (the home tests), `web/e2e/nebula-arrival.spec.ts`, `docs/decisions/WT-73.md`.

**Reads / must not touch.** `docs/design/MOTION.md` in full: §9a is this worktree's spec, §11 its budgets, §12 its accessibility rules. `docs/nebula/CHAT.md` §6. `lib/motion/tokens.ts`: no new value. `components/nebula/chat/` is WT-72's: wrap its composer, do not restyle it.

**Steps**

1. **Draft store** (`lib/nebula/draft.ts`). The text and the caret, outside React (`useSyncExternalStore`), shared by Home's bar and the composer.
2. **Travel.** On the first printable character in either Home bar (a paste counts; not during IME composition, not with ⌘ or Ctrl held), write the draft and `router.push("/nebula")`. Prefetch the route when Home mounts. Home's input keeps taking keys until the new page commits. The composer mounts with the draft and takes focus and the caret in a layout effect, in that commit. A second trigger while travelling does nothing.
3. **The shared bar.** Wrap Home's bar and the composer in `<ViewTransition name="nebula-bar">`. They are the same size, so the group only translates. Timing from MOTION.md §9a (`slow`, `standard`). The old snapshot fades at once so the live text is what you see.
4. **Same shell.** `SkyPage` answers a path change with the page crossfade only when the two paths are in different shells: `/nebula` to `/nebula/[id]`, or one chat to another, crossfades the thread alone (a boundary inside WT-72's layout).
5. **The galaxy** (`draw/swirl.ts`, pure). Given the dust's positions, the bar's box and a progress from 0 to 1: each point moves along one of two spiral arms, at most three quarters of a turn, its radius easing down to a ring on the bar's edge. The star field's pose turns at most 3° about the bar's centre and dollies 1 to 1.03. The engine runs it for `scene`, then releases the dust to its idle orbit and the field on `settle`. It follows the bar's cached box; the loop still reads no layout.
6. **Greeting and list.** The greeting rises 8 px and fades in from 120 ms (`base`, `enter`); the chat list comes 16 px from the left from 160 ms (`slow`, `enter`), as one move. Its rows do not stagger.
7. **The other cases.** A second arrival in the session: the glide and the crossfade only, on `base` (a `sessionStorage` flag). Back to Home: the bar glides back, no galaxy. Reduced motion, or a still sky: the route changes at once. No view-transition support: the same.
8. **Home's examples.** A chip travels with its text in the composer and sends nothing (CHAT.md C5).
9. **Home's tests.** The four examples and "⌘K, type, Enter" now end at `/nebula` with the text in the composer. The routes they used to open move to the free path's tests on `/nebula`. The unroutable-prompt test goes: Nebula answers anything.
10. **Phones.** Try the handover on a real phone. If the keyboard drops, phones (`pointer: coarse`) travel on send instead, and the decisions file says so.
11. **Review.** Record the arrival, step through it frame by frame, run `/emil:review-animations` on the diff, and fix what it finds in its own commit.

**Done when**

- [ ] Typing 40 characters with no delay, starting on Home, leaves all 40 in the Nebula composer, with focus there and the caret at the end. The same under reduced motion.
- [ ] IME composition on Home finishes before travelling; the composed text arrives whole.
- [ ] The bar's text never stretches or blurs in flight (recording in the PR).
- [ ] The ring closes on the bar as it settles, within `scene`. Nothing flashes.
- [ ] A second arrival in the session plays no galaxy.
- [ ] Switching chats fades the thread and not the list.
- [ ] The sky's work per frame stays under 4 ms on average during the arrival (`make perf`), and no layout shift is recorded.
- [ ] Back from `/nebula` returns to Home with the draft still in the bar.
- [ ] Nothing is sent, and no model is called, by travelling.

**Tests.** Unit: `swirl` (progress 0 is where the dust was, progress 1 is on the ring, the radius never grows, reduced motion returns the end state, the field's turn stays within 3°); the draft store; the trigger rule (which keys travel). e2e: the journeys above, the keyboard-only path, reduced motion, the back button, layout shift. Perf: the arrival under `sky-perf.spec.ts`.

**Demo.** `NEXT_PUBLIC_GLINT_MOCK=1 PORT=3073 make dev-web`, open `/`, type "What protects Adobe's margin?".

**Decisions to record** (`docs/decisions/WT-73.md`). The spiral's constants and what the recording showed. What phones do. How the trigger treats paste, IME and shortcuts. Whether the transition type is set with React's API or a data attribute.

**Gotchas.** Focus moved in the same commit keeps the keystrokes; focus moved a frame later drops one. During a view transition the root's pseudo-elements sit over the page: `sky.css` already lets clicks through. `--sky-left-at` shifts the old page by its scroll; the bar's group must not inherit it. The closing bar at the foot of Home travels too, from further away: check its glide does not cross the top bar. MOTION.md rule 1's exception covers this move and no other.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-73 (nebula-arrival).
Your brief: docs/worktrees/WT-73-nebula-arrival.md. Read docs/design/MOTION.md in full first; §9a is your spec.
Typing is never blocked and no keystroke is lost. Existing motion tokens only.
```
