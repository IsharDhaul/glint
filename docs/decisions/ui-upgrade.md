# UI upgrade decisions (branch `ui-upgrade`)

One dated line for each non-obvious choice in the Hallmark, unslop and hairline upgrade. The brief asked for no check-ins, so where something was ambiguous the safest option was taken and recorded here.

## Setup

- 2026-12-05: **The branch starts from `origin/main` at `aab81c7`** (local `main` was two commits behind). `brag-output/` and `glint-ui-upgrade.md` stay untracked and untouched; they are not part of this upgrade.
- 2026-12-05: **`web/node_modules` was stale.** `@dnd-kit/*`, `@floating-ui/react` and `@visx/*` were in the lockfile but not installed, so `/dev/kitchen-sink` returned HTTP 500. Fixed with `npm ci`, which makes no dependency change.
- 2026-12-05: **Hallmark's render tier needs `puppeteer-core`.** It was installed into the session scratchpad and passed as `HALLMARK_PUPPETEER`; it is not a project dependency.
- 2026-12-05: **Theme: Almanac, dealt 1/3** (`docs/ui-audit-before.md` § Theme choice). The user chose to replace the Night/Assay forest, sand and purple values with a dealt Hallmark theme. The theme *names* `night` and `assay` stay because `Theme` is a contract enum (`contracts/enums.py`); only their values change.
- 2026-12-05: **"—" stays the missing-value glyph.** Hallmark gate 19 reads an em dash as copy punctuation. In Glint it is the null marker required by CLAUDE.md principle 3, so the gate is dismissed for it on the record.
