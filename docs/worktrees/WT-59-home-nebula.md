# WT-59 · home-nebula ★

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 13 | L | WT-57, WT-58 | `wt59-home-nebula` | `worktree-wt59-home-nebula` | api 8059 / web 3059 |

**Goal.** `/` is a prompt. You ask Nebula; it opens the right page with the work started. Below the prompt, four exhibits show real answers and grow under the cursor.

**Owns.** `web/src/app/page.tsx`, `web/src/components/home/`, `web/src/components/ui/Exhibit.tsx`, `web/src/components/ui/PromptBar.tsx`, `web/src/lib/ask.ts` and its tests, the home mocks, `web/e2e/home.spec.ts`, `docs/decisions/WT-59.md`.

**Reads / must not touch.** `docs/design/DUNE.md` §1 and §5, `docs/design/MOTION.md` §5 (acts), §7 (exhibits), §9 (working state), the Home artboard. `components/sky/` and `lib/motion/` are WT-58's: use them, do not edit them. No contract changes.

**Steps**

1. **Hero.** Line above, headline, lead and prompt bar as DUNE.md §1. On first load the headline resolves word by word (`scene`, 160 ms apart); the lead and bar follow. Text is in the HTML from the start.
2. **Prompt bar.** A real `<form>` with a labelled input, the Nebula chip, "Add a filing", ⌘K to focus, and a send button. The placeholder types four full example prompts in turn and stops when the input has focus or text. Four example chips below, each a full request.
3. **Routing (`lib/ask.ts`).** Pure function: text in, `{intent, ticker?, side?, text}` out. Version 1 is rules, not a model:

   | Reads like | Goes to |
   |---|---|
   | find, screen, filter, "under 20x", a list of conditions | `/screener` with the sentence handed to the natural-language screen (WT-13) |
   | a company plus a question, "what", "why", "research" | `/research/[ticker]` |
   | "pitch", "long", "short", "slides" | `/pitches/[ticker]` with the side |
   | "should the fund", "buy", "sell", "debate" | `/fund/room` with the ticker |
   | none of these | stay; show "Try one of these" with the four examples |

   Tickers and names resolve through the existing company search. No model is called from the prompt bar. If the destination will call a model, the bar says what it costs before sending ("A report costs about $0.13").
4. **Exhibits.** Four scenes (Screen the market, Read with sources, Build the pitch, Argue the trade): a "You" bubble with the prompt, a title, one or two sentences, a link, and the exhibit. Each exhibit is real sample data with its "Illustrative sample" label.
5. **`<Exhibit>`.** Implements MOTION.md §7 in full: hover intent, lift, tilt, spotlight, play once, neighbours recede, sky answers, settle on leave, press, keyboard focus, touch, reduced motion. Registers with `useSkyFocus`.
6. **Scroll.** Declare the home acts from MOTION.md §5 to the sky. Scene titles light word by word; exhibits use `<Reveal>`.
7. **Proof and close.** Three figures from the current build (never hard-coded), three rules in a sentence each, the Nebula and Spark card, the prompt bar again.
8. **Working state.** On send: `setWork('sent')`, then the route change. The destination page owns `streaming` and `done`.
9. Remove the old home sections (five steps, day in your fund, roadmap, call reader).

**Done when**

- [ ] Each of the four examples lands on the right page with the right company and side, by mouse and by keyboard alone.
- [ ] An unroutable prompt shows the examples and calls nothing.
- [ ] Hovering an exhibit: it grows, tilts toward the cursor, its sample plays once, the others recede, dust gathers on it. Leaving settles it. Keyboard focus gives the same without tilt. (Recording in the PR.)
- [ ] No layout shift from any hover or scroll effect; 60 frames a second while scrolling.
- [ ] The three figures match `/api/meta` for the current build.
- [ ] No model call on load or on send (test from WT-50 still passes).

**Tests.** Unit: `ask.ts` table-driven cases, including tickers that are also words. e2e: the four routes; unroutable prompt; hover and focus transforms; reduced-motion screenshot; ⌘K focuses the bar.

**Demo.** `make dev` in mock mode; type "Pitch Adobe long, ten slides".

**Decisions to record** (`docs/decisions/WT-59.md`). The routing rules and their known misses; hover-intent delay and tilt limit if they move; what each exhibit's "play" shows.

**Gotchas.** A model-based router (Spark classifies the prompt) is WT-54's, behind the same `ask()` signature; do not start it here. Principle 10: the three figures come from the API. Spark's line must not mention calls while they are hidden (WT-61).

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-59 (home-nebula).
Your brief: docs/worktrees/WT-59-home-nebula.md. Read docs/design/DUNE.md and docs/design/MOTION.md in full first.
The prompt bar routes; it does not chat. Exhibits follow MOTION.md §7 exactly.
```
