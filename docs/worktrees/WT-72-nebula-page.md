# WT-72 · nebula-page ★

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 15 | L | CONTRACT: conversations | `wt72-nebula-page` | `worktree-wt72-nebula-page` | api 8072 / web 3072 |

**Goal.** `/nebula` is where you talk to Nebula: a composer with a model and an effort picker, the thread, and your earlier chats on the left. Built in mock mode against the contract, so it does not wait for the engine.

**Owns.** `web/src/app/nebula/` (`layout.tsx`, `page.tsx`, `[id]/page.tsx`), `web/src/components/nebula/chat/`, `web/src/components/ui/PromptBar.tsx`, the model card in `web/src/components/home/Home.tsx`, `web/src/components/layout/nav.ts` (the "Ask Nebula" entry), the Nebula routes in `web/src/mocks/` (`handlers.ts`, a `nebula.ts` store), the Nebula hooks in `web/src/lib/api/hooks.ts`, `web/src/lib/nebula/` (not `draft.ts`, which is WT-73's), in `web/src/components/home/AskBar.tsx` only what the new bar needs to keep Home working, `web/e2e/nebula-chat.spec.ts`, the Spark line in `web/src/app/dev/kitchen-sink/Lamplight.tsx`, `docs/decisions/WT-72.md`.

**Reads / must not touch.** `docs/nebula/CHAT.md`, `docs/design/DUNE.md` (D9: a session reads like a session; D11, D12), `docs/design/MOTION.md` §9 and §9a. `components/sky/` and `lib/motion/` are WT-58's: use `useSky().setWork` and the tokens. `components/room/` is the pattern to follow, not to edit. The travel from Home and the transition are WT-73's: Home's bar keeps routing as it does today until then. `web/mocks/nebula.json` is WT-71's export: until it lands, hand-build it in the contract's shapes and say so in the decisions file.

**Steps**

1. **Shell** (`app/nebula/layout.tsx`). Two panes under the top bar, each scrolling on its own: the chat list (280 px, resizable, as `RoomShell` does it) and the session. Below 1100 px the list folds behind a button. The layout persists between `/nebula` and `/nebula/[id]`, so the list never remounts.
2. **Chat list.** "New chat", then chats grouped by day (`byDay` from the room), newest first, the open one marked. Rename and delete from a row's menu; delete asks for the title, as saved screens do. Rows are one line, cut with an ellipsis; skeleton rows have the row's height.
3. **Composer.** `PromptBar` becomes a growing `<textarea>` (Enter sends, Shift+Enter is a new line, up to eight lines) and its "Nebula, thorough" chip becomes the Nebula chip and two pickers from `GET /api/nebula/options`: the model by Anthropic's name, and the effort (Low, Medium, High, Extra high, Max). Each picker button is as wide as its widest label. The last choice is kept per browser. Home's bar gets the same bar (it must match for WT-73).
4. **The line under the bar.** Before sending: what a reply costs ("About $0.04 a reply at your average this month", or the run cap with no history), from `/api/usage` through `lib/generate.ts`. And the free path (CHAT.md C6): where `ask()` would open the request with no model, as a link. No key, or the budget spent: say so, and the free path is the answer.
5. **Empty state.** A greeting, the composer in the middle of the pane, the four examples as chips. A chip fills the composer; it does not send (C5).
6. **Thread.** At a 760 px measure, as the room's transcript. Your message in the "You" bubble. Nebula's turn: step rows as they arrive ("Read ADBE's metrics · 14 figures"), each opening to its figures with tag, period and accession (`RoomParts`); then the answer: prose with cited figures linked to their source, "What I don't know", "Questions this raises", and the cards (open the report, open in the screener, take it to the agent room, generate a report with its cost). Nebula's own assumptions and filters carry the "A choice, not a fact" badge. Under each answer: model, effort, cost, build.
7. **While it works.** Follow the events stream (`EventSource`, with the room's polling fallback in mock mode and its "Reconnect" state). `setWork('sent')` on send, `'streaming'` at the first step, `'done'` on the answer with the answer as target, `'failed'` on a plain view. The text always says what the sky shows: the step that is running.
8. **Plain views.** No key, budget spent, run cap, refusal, grounding failed: the reason in a sentence, the tool results that were read, and the free path. Never an empty reply.
9. **First send.** `POST` creates the chat, the URL becomes `/nebula/<id>` without remounting the layout, and the composer moves from the middle to the foot of the thread (`slow`, `standard`).
10. **Spark out of the UI.** Home's "Nebula and Spark" card becomes one card about Nebula. The kitchen sink's naming note follows DUNE.md D11.
11. **"Ask Nebula"** in the top bar and the menu opens `/nebula` and focuses the composer.

**Done when**

- [ ] In mock mode: send a question, watch four steps arrive, read the answer with its sources; reload and the chat is in the list and opens as it was.
- [ ] Rename and delete work by keyboard alone; a deleted chat is gone from the list.
- [ ] The pickers show the config's models and efforts by name, remember the last choice, and the cost line follows the model.
- [ ] Every plain view (five reasons) says why and offers the free path. No reply is empty.
- [ ] No layout shift: the list loading, the first step arriving, the answer landing, a picker changing its label, the composer growing. (A layout-shift observer inside `<main>` reports nothing, as `home.spec.ts` checks today.)
- [ ] Axe clean at 1440 and 390. Every control reachable by keyboard; the thread is a live region that announces a step and the answer once.
- [ ] Reduced motion: final states, no composer glide, a still sky.
- [ ] "Spark" appears nowhere in `web/src`.
- [ ] No model call on load or on travel (the WT-50 test still passes); `POST` a message is the only thing that can spend.

**Tests.** Unit: the mock store (ordering, soft delete, the scripted steps), the cost line, the picker's memory, grouping by day. e2e (`nebula-chat.spec.ts`, mock mode): the journeys above at 1440 and 390, each plain view, keyboard only, reduced motion, layout shift, axe.

**Demo.** `NEXT_PUBLIC_GLINT_MOCK=1 PORT=3072 make dev-web`, open `/nebula?mock=ok`, ask "What protects Adobe's margin?".

**Decisions to record** (`docs/decisions/WT-72.md`). The mock's scripted timing. What a step row says for each tool. Where the cost estimate comes from with no history. How a cited figure links to its source. Anything in the artboards' spirit that was not built.

**Gotchas.** `SkyPage` crossfades the whole page when the path changes: switching chats must not fade the list (WT-73 adds the same-shell rule; until then, change the chat with `history.replaceState` or accept the fade and note it). A figure never sits straight on the sky: the thread's cards are surfaces. `Menu` and `Select` already have their motion; add none. Principle 13: the mock's chats are illustrative and labelled. `web/package.json` gets no new dependency.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-72 (nebula-page).
Your brief: docs/worktrees/WT-72-nebula-page.md. Read docs/nebula/CHAT.md, docs/design/DUNE.md and docs/design/MOTION.md first.
It is a session, as the agent room is: steps as they happen, then the checked answer. Nothing moves the layout.
```
