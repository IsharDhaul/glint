# Presets

One JSON file per preset, named `<id>.json` (SPEC §2.8). Shape (`glint.contracts.api.Preset`, minus `id`):

```json
{
  "name": "Magic Formula",
  "summary": "One line on what it finds.",
  "how_to_read": "What the screen looks for, and what it misses.",
  "source": "Greenblatt, The Little Book That Beats the Market (2005)",
  "screen": { "dsl_version": 1, "...": "a Screen (contracts/screen.schema.json)" }
}
```

Rules:

- Presets may use only **P0** metrics.
- Thresholds are starting points; WT-10 tunes them on real data so each returns a workable list.
- Presets never claim returns.
- WT-04 commits the first three (`magic-formula`, `quality-compounders`, `dilution-watch`); WT-10 owns the rest.
