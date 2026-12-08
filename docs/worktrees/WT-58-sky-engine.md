# WT-58 · sky-engine ★

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 13 | L | WT-57 | `wt58-sky-engine` | `worktree-wt58-sky-engine` | api 8058 / web 3058 |

**Goal.** One sky behind every route that follows the cursor, moves in depth as you scroll, and points at what you are reading. Calm in amplitude, exact in timing, and never in the way.

**Owns.** `web/src/lib/motion/`, `web/src/components/sky/`, `web/src/components/ui/Reveal.tsx`, the sky mount in `web/src/app/layout.tsx`, the "Reduce motion" toggle (`PrefsToggles.tsx` and its Settings row), `experimental.viewTransition` in `next.config.ts`, `web/e2e/sky.spec.ts`, the `perf` test for the sky, `docs/decisions/WT-58.md`.

**Reads / must not touch.** `docs/design/MOTION.md` (all of it; §2 tokens, §3 signals, §4 layers, §8 routes, §10 structure, §11 budgets, §12 accessibility), `docs/design/dune/sky-reference.js` (behaviour reference from the mocks). Must not touch: `web/package.json` (no new dependency; `motion` is already there), page components, `components/home/` (WT-59).

**Steps**

1. **Tokens.** `lib/motion/tokens.ts`: durations, curves and springs exactly as MOTION.md §2. Export CSS variables for the curves and durations so CSS and Motion agree.
2. **Signals.** `useSkySignals()`: scroll position, per-act progress, smoothed velocity, pointer in window fractions, all as motion values. No React state per frame.
3. **Canvas.** `SkyCanvas`: three star depths, dust, constellation, rail. Pure draw functions under `sky/draw/`. Stars snapped to device pixels. Seeded, so the field is the same on every load.
4. **Photos.** `SkyPhotos`: the four images as DOM layers with `mix-blend-mode: screen`, each with its scroll rate, lean, scale, rotation and opacity curve driven by motion values. A page declares its acts; the default is "header then body".
5. **Cursor follow.** The field leans toward the pointer through the `follow` spring; depth table in MOTION.md §4. Dust drifts after the cursor.
6. **Focus registry.** `useSkyFocus(ref)`: an element registers its box (ResizeObserver and IntersectionObserver, cached). The provider picks one active box: hovered first, else nearest the centre, else none. Dust gathers on it and its constellation draws.
7. **Reveal.** `<Reveal>` rises 22 px and fades in, scrubbed by its own view progress, reversible. Use CSS scroll-driven animation inside `@supports`, with the end state as the default; fall back to a motion value.
8. **Routes.** Mount the sky once in the root layout. Page content crossfades with `<ViewTransition>`; the field eases 24 px in the direction of travel. No support means an instant change.
9. **Working state API.** `useSky().setWork('idle' | 'sent' | 'streaming' | 'done' | 'failed', ref)` implementing MOTION.md §9. WT-59 and WT-60 call it.
10. **Guards.** Reduced motion (system or the Settings toggle) gives one settled frame. Pause when hidden or off screen. Step down on slow devices as in MOTION.md §11.

**Done when**

- [ ] Home in mock mode holds 60 frames a second while scrolling on the reference laptop; sky work averages under 4 ms a frame (numbers in the PR).
- [ ] Moving the cursor moves near, mid and far stars by different amounts, with visible lag and no snap (short screen recording in the PR).
- [ ] Scrolling back reverses every scroll effect.
- [ ] Reduced motion: still sky, final states, stored screenshot matches.
- [ ] The loop reads no layout (a test fails if `getBoundingClientRect` is called inside the frame).
- [ ] axe clean at 1440 and 390; nothing in the sky is focusable.

**Tests.** Unit: spring step, depth mapping, focus choice, constellation points outside the box, reduced-motion values. e2e: `sky.spec.ts` (canvas present, lean changes with pointer, reveal reaches 1 at page end, no console errors). Perf: scripted scroll under the `perf` marker.

**Demo.** `make dev-web` in mock mode: move the cursor across `/`, scroll, open Research, press back.

**Decisions to record** (`docs/decisions/WT-58.md`). Final spring values if they move from the spec, and why; star and dust counts; whether CSS scroll-driven reveals shipped or the motion-value path did; measured frame cost.

**Gotchas.** `position: fixed` canvas plus `mix-blend-mode` photos must share a stacking context with the ground. Safari handles some view transitions differently: test it. Firefox has scroll-driven animations behind a flag, so the fallback is the main path there. The mock's loop reads layout every frame; do not copy that.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-58 (sky-engine).
Your brief: docs/worktrees/WT-58-sky-engine.md. Read docs/design/DUNE.md and docs/design/MOTION.md in full first.
Amplitude is capped in MOTION.md: if something feels flat, add a layer, not distance or speed.
```
