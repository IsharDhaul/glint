# Nebula: what's left to build

Written 8 Dec 2026 from the design report "Nebula: Agent Design Report" (Claude Doc: https://claude.ai/artifact/WyeMZvNHXB7qqg6UdKKhrt). This file decides; the report explains, with its sources.

Nebula is Glint's agent (`docs/design/DUNE.md` D5): the analyst, risk manager and portfolio manager that research, debate and propose trades for the paper fund. Most of what the report recommends already exists. Seven worktrees, WT-63 to WT-69 (wave 14), add the rest.

## 1. What already exists, and what the report adds

| Report recommendation | In Glint today | Gap | Worktree |
|---|---|---|---|
| Code sizes positions and enforces limits | Mandate checker, a pure function, at proposal, revision and decision (WT-22, WT-33) | None | — |
| Append-only decision ledger | Hash-chained ledger; every decision stores agent, model, prompt version, inputs (WT-26, WT-33) | None | — |
| Code computes every number; the model writes | Principle 10, grounding on every turn (WT-21) | None | — |
| Spend caps in code | $50 a month, $1 a run, `glint llm usage` (WT-21) | Spend ladder, model per role, batch | WT-68 |
| One analyst, a critic, one PM; no debate rounds | Analyst → limit check → risk → one revision → PM → you (WT-33) | None; keep it this size | — |
| Judge against passive and screen-only baselines | NAV against SPY; 30- and 90-day outcome reviews (WT-26) | Equal-weight screen and screen-only books, process metrics, calibration | WT-63 |
| Probability, ranges, kill criteria, "no trade" as the default | `conviction`, exit triggers in WT-26's grammar | `p_thesis`, upside and downside, kill criteria, key unknowns, a no-action answer, abstention rules in config | WT-64 |
| Cited evidence from new filings | Digest claims from XBRL; 10-K and 10-Q text (WT-24) | 8-K press releases, what's new since a date, verbatim excerpts by id | WT-65 |
| Review holdings on a schedule or a trigger | Runs start only from saved screens | Holding reviews: weekly, new filing, a 2σ move, a trigger near; hold by default; a regime signal | WT-66 |
| Thesis per company, lessons you approve, no raw transcripts in prompts | Earlier decisions and their reviews in the inputs | Thesis versions, weekly reflection, approved lessons, a drift guard | WT-67 |
| Show the record honestly | Fund page and agent room (WT-48; Dune redo in WT-60, WT-62) | Scorecard, thesis cards, review rows, lessons queue | WT-69 |

**Kept as Glint decided.** Orders fill at the next session's close (D6), not the next open the report suggests: the fills are already tested and the difference is small for an end-of-day fund. Price return only (D18). No backtest results in the UI until WT-14 (PLAN.md §9.2): the baselines in WT-63 are shadow books that start at the fund's inception and run forward, not backtests. Agents never see a stress score (D9).

**Skipped for now** (the report's "skip" list, applied to Glint): more debate rounds or more agents; vector databases and embeddings; fine-tuning, FinGPT, FinRL, qlib models; LLM replays of history before a model's training cutoff (only the forward record counts, so the leakage probe waits for WT-14); web search inside decisions; LangGraph or another framework; transcripts (D9); any real-money broker (§9.4).

## 2. Decisions

| # | Decision | Why |
|---|---|---|
| N1 | The scorecard (WT-63) is computed on read from the ledger, the builds and saved-screen runs. Nothing is written for the baselines. | No migration, and the fund's records stay the fund's alone (principle 12). |
| N2 | Baselines use the screen results stored at the time; a screen is never re-run on a past build to fill a gap. | Re-running today's screen on yesterday is look-ahead, and point-in-time metrics are WT-14's job. |
| N3 | Abstention is enforced in code: below `abstain.min_p_thesis` in `config/agents.yaml` the analyst's first proposal becomes no action, whatever the prose says. A revision after the risk manager's challenge is not compared with it and goes on to the PM (one with no `p_thesis` is still refused); in a holding review only an add is compared (decided 2026-12-11: decisions/WT-64.md, WT-66.md). | Limits are code (principle 11); the threshold is config (principle 8). |
| N4 | A trade in a holding review must cite evidence newer than the last review, or code turns it into a hold. | The report's main guard against overtrading. |
| N5 | Prompts carry structured history only: thesis versions, decisions, reviews, approved lessons. Never an earlier turn's prose. | Inherited goal drift: models copy drift from transcripts put in front of them. |
| N6 | A lesson enters a prompt only after Ishar approves it, and it expires after 90 days unless approved again. | Lessons from a few noisy outcomes are guesses; a person decides. |
| N7 | The Batch API is for scheduled work only (holding reviews, reflection, evidence labels). The room you watch stays live. | Batches take up to 24 hours; a debate you are watching can't wait. |
| N8 | Opus 5.5 may run the PM turn and the weekly reflection; Sonnet 5.5 stays the default for every other turn, Haiku 5.5 for labels. (The name Spark was retired on 11 Dec 2026: DUNE.md D11.) | The two calls that see everything get the strongest model at about $3 a month. |

## 3. The worktrees

| WT | Name | Needs merged | Size | Runtime model spend | Build with |
|---|---|---|---|---|---|
| 63 | nebula-scorecard ★ | — | M | $0 | Opus 5.5, high |
| 64 | nebula-decision-fields ★ | WT-54 | M | ≤ $3 | Fable 5.2, high |
| 65 | nebula-filing-evidence | — | M | ≤ $1 | Opus 5.5, high |
| 66 | nebula-holding-reviews ★ | 64, 65 | L | ≤ $3 | Fable 5.2, high |
| 67 | nebula-theses-and-lessons | 64, 66, and ~10 decisions with 30-day reviews | M–L | ≤ $1 | Fable 5.2, high |
| 68 | nebula-cost-levers | 66 (or spend past $20 in a month) | M | ≤ $2 | Opus 5.5, medium (high for the batch step) |
| 69 | nebula-fund-views | 60, 62, 63, 64 (66 and 67 for their panels) | M | $0 | Opus 5.5, high |

★ = Nebula's critical path: 63 → 64 → 66, then WT-35 (autonomy) once its gate opens.

```
              WT-54 (finishing)
                   │
WT-63 scorecard    WT-64 decision fields     WT-65 filing evidence
   │                   └──────────┬──────────────┘
   │                        WT-66 holding reviews ★
   │                           │            │
   │          WT-67 theses and lessons    WT-68 cost levers
   │                           │            │
   └──── WT-69 fund views ◀────┘            │
         (also needs WT-60, WT-62)          │
                                            ▼
                            WT-35 autonomous (gate: 90 days and 20 reviewed decisions)
```

## 4. Order, with the work already in flight

At most three worktrees are active at once (README §8.2 rule 6). Today: WT-54 is finishing (its second PR brings the 8 Dec fill and tags `v0.3.0`), and the Dune wave (WT-57 to WT-62) is queued with WT-55. Nebula's engine work and Dune's web work own different paths, so the only limit is your review attention.

| Round | Slot 1 | Slot 2 | Slot 3 | Why this order |
|---|---|---|---|---|
| 1 (now) | WT-54, finishing | WT-57 ★ | **WT-63** | 63 is engine-only, costs nothing to run and needs nothing merged; start the scorecard while the record is short |
| 2 | WT-58 | WT-60 | **WT-64** | 64 needs WT-54 merged (54 owns the agent prompts). WT-61 (S) fills any slot that frees |
| 3 | WT-59 | WT-62 | **WT-65** | 65 is independent; it can swap into round 2 if 64 waits on WT-54 |
| 4 | WT-55 | **WT-66** | — | 66 needs 64 and 65. Keep the third slot free: 66 changes the debate flow and deserves the attention |
| 5 | **WT-67** | **WT-68** | **WT-69** | 67 needs reviews that have matured (first 30-day reviews from about 6 Jan 2027). 69 needs WT-60 and WT-62 merged |
| 6 | WT-35 | | | Gate opens no earlier than 7 Mar 2027 (day 0 was 7 Dec 2026), with 20 reviewed decisions. 66 and 68 should be merged first, so autonomy runs the review loop under the spend ladder |

**What can run side by side**

- **63 with anything.** It adds `engine/glint/scorecard/` and one registration line in `fund/cli.py`.
- **64 with 65.** 64 edits `engine/glint/agents/` and `contracts/room.py`; 65 adds `engine/glint/evidence/`. No shared file.
- **67 with 68 with 69.** Memory, the gateway and the web are separate paths. 67 calls the gateway but doesn't edit it.
- **Not 64 with 66.** Both edit `agents/roles.py`, `debate.py` and the prompts. 66 starts when 64 merges.
- **Not 66 with WT-35.** WT-35 schedules `glint fund review` after the refresh; it needs 66's command to exist.

**Overlaps with other worktrees**

| Nebula WT | Touches | Other worktree | Rule |
|---|---|---|---|
| 64 | `contracts/room.py` (new optional fields, a NO_ACTION status) | WT-60 reads it ("no contract changes") | 64's contract PR is additive. If WT-60 is open, it rebases and may show the fields; otherwise WT-69 does |
| 66 | New ledger event `REVIEW`, a `review` debate kind | WT-60 renders debates | WT-60 shows unknown kinds as plain turns; WT-69 gives reviews their compact row |
| 63, 69 | `/fund` | WT-55, WT-62 | 69 starts after both merge; it adds `components/nebula/` and mounts panels, nothing else |
| 68 | `engine/glint/llm/` | WT-21's rules, WT-54's quote exemption | Grounding rules don't change |

## 5. Build model and effort

Two different models are involved, and they are paid for differently.

- **Build model:** the Claude Code session that writes each worktree's code. It runs on your Claude plan's usage, not Glint's API key.
- **Runtime model:** what Nebula calls inside Glint, set in `config/llm.yaml` and paid from the monthly API budget ($50 when this was written; $100 from 11 Dec 2026).

**Build model and effort per worktree**

| WT | Model | Effort | Why |
|---|---|---|---|
| 63 scorecard | Opus 5.5 | high | Arithmetic and point-in-time rules with a clear spec; correctness matters, judgement less so |
| 64 decision fields | Fable 5.2 | high | Designs the schema and prompt every later decision rests on, plus a contract change |
| 65 filing evidence | Opus 5.5 | high | Parsing and exact offsets; the label step copies WT-30's pattern |
| 66 holding reviews | Fable 5.2 | high | Changes the debate flow next to the mandate checker and the ledger, where a subtle bug costs most |
| 67 theses and lessons | Fable 5.2 | high | Memory design and the drift guard are judgement calls |
| 68 cost levers | Opus 5.5 | medium; high for step 3 | Mechanical work behind an existing gateway; the Batch API step has more edge cases |
| 69 fund views | Opus 5.5 | high | UI inside an existing design system; switch to Fable 5.2 if the first pass looks generic |
| Review subagent (all) | Opus 5.5 | high | It only reads, and needs fresh eyes more than the strongest model |

How to read the effort levels: **medium** for well-specified, mechanical steps; **high** as the default for engine work that produces numbers or touches the debate; **xhigh** only when a session is stuck on the same bug twice. Higher effort thinks longer per step, so it is slower and uses more of your plan. If Fable usage runs short, Opus 5.5 at xhigh is the fallback for 64, 66 and 67.

**Runtime models (what Nebula itself calls)**

| Purpose | Model | Set by |
|---|---|---|
| Analyst, risk, revision, review turns, research, pitch | Sonnet 5.5 | `models.reasoning` (today) |
| PM turn, weekly reflection | Opus 5.5 (optional) | `models.by_purpose` (WT-68) |
| Evidence labels, call labels | Haiku 5.5 | `models.fast` (today) |
| A reply in Nebula's chat (docs/nebula/CHAT.md) | the model picked in the composer; Sonnet 5.5 at Medium by default | `chat` in `config/llm.yaml` (wave 15) |

Spend to build all seven: about $10 of runtime calls (recordings and evals), within the monthly cap. The report estimates a nightly Nebula at about $31 a month once 66 to 68 are in.
