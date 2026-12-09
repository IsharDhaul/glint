# WT-65 · nebula-filing-evidence

| Wave | Size | Needs merged | Worktree | Branch | Ports |
|---|---|---|---|---|---|
| 14 | M | — (new module; WT-66 wires it into the agents) | `wt65-nebula-filing-evidence` | `worktree-wt65-nebula-filing-evidence` | api 8065 / web 3065 |

**Build with:** Opus 5.5, effort high. **Runtime model spend:** at most $1 (the label eval on Haiku 5.5).

**Goal.** For any company and date, list what the SEC published since then, as evidence Nebula can cite by id: new 10-K, 10-Q and 8-K filings, the earnings press release (8-K Exhibit 99.1), risk-factor headings added or removed, and guidance sentences quoted word for word.

**Owns.** `engine/glint/evidence/` (new), `config/evidence.yaml` (new), the `glint evidence` command (its sub-app registered in a small hotspot PR, as WT-18 did), new 8-K fixtures added through `glint fixtures sec-text`, `evals/evidence/`, `engine/tests/evidence/`, `docs/decisions/WT-65.md`.

**Reads / must not touch.** `engine/glint/filingtext/` (WT-24: sections, headings, offsets; use it, don't edit it), `core/http.py` (the only SEC gateway), the submissions data from ingest, `calls/classifier.py` as the pattern for labels. Must not touch: `agents/` (WT-66 wires evidence in), `calls/` (D9: evidence never reads a stress score).

**Steps**

1. **Filings since a date.** From the ingested submissions: form, accession, acceptance time, items. Forms 10-K, 10-K/A, 10-Q, 10-Q/A, and 8-K with items 2.02, 7.01 or 8.01. Dates are acceptance times, never period ends.
2. **Availability rule.** An item accepted after 16:00 New York time is available from the next session; date-only items too. One function, tested.
3. **Press releases.** Fetch 8-K Exhibit 99.1 through `core/http.py`, cache it in `raw/sec-text` like WT-24, and extract text with character offsets.
4. **Risk-factor changes.** Headings added or removed against the previous 10-K, from WT-24's extractor. Code, no model.
5. **Guidance sentences.** Spark (Haiku 5.5) labels sentences in a press release as guidance raised, lowered, reaffirmed or none, and returns the sentence verbatim. Grounding: the quote must match the text at its offsets exactly, or the label is dropped. Eval on 20 hand-labelled real press releases: precision and recall per label, cost.
6. **Evidence items.** One shape: `id` (accession and offsets), form, acceptance time, available-from session, kind, verbatim text, and a label marked as a model's choice where there is one. `glint evidence TICKER --since DATE [--json]`.

**Done when**

- [ ] The filing list for AAPL and ADBE since 1 Jun 2026 matches EDGAR, checked by hand (in the PR).
- [ ] Every quote round-trips to its offsets (property test over the fixtures).
- [ ] The availability rule has tests on both sides of 16:00 and for date-only items.
- [ ] Label eval results and cost in the decisions file; no network in tests.

**Tests.** Fixture filings; offset round-trip; risk-heading diff; recorded label suite.

**Demo.** `glint evidence ADBE --since 2026-09-01`

**Decisions to record.** The 8-K items kept; label definitions; the cut-off time rule.

**Gotchas.**
- SEC: a User-Agent with contact, at most 8 requests a second, as `core/http.py` already does.
- Some 8-Ks put the release in Exhibit 99 or 99.2; say what you found, never guess.
- A label is a model's choice; the quote is the fact.

**Paste-in prompt**

```
Follow the standard prompt in docs/worktrees/README.md §8.10 for WT-65 (nebula-filing-evidence).
Your brief: docs/worktrees/WT-65-nebula-filing-evidence.md. Read docs/nebula/NEBULA.md and the WT-24 and WT-30 decisions first.
SEC only through core/http.py. Budget $1.
```
