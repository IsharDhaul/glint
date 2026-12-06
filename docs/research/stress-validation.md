# Does the stress read predict anything? A validation study for real transcripts

Written in WT-30 (PLAN.md §5.2, §9.2). **Not run.** Glint has no real transcripts (D9). This document fixes the design now, before anyone sees a result, so that the result can't shape the method. Until a run of this study passes the bar in §8, the stress read stays a reading aid: `agent_visible: false` in `config/stress.yaml`, and no agent, pitch or fund decision reads it.

Educational tool. Not investment advice.

## 1. The question

On real earnings calls, does management's language (the stress features of WT-28 and the non-answer rate of WT-30's classifier) tell us anything that isn't already in the numbers and the price? There are two kinds of "anything":

- **Prices:** the stock's return over the following 1, 5 and 60 trading days, against a sector-matched baseline.
- **Fundamentals:** whether the next quarterly filing disappoints, measured on the filing's own figures and not on analyst estimates.

A score that predicts neither is a description of tone. It may still help a person read a call, but it is not a signal.

## 2. What is tested

Each call gets the read Glint already computes, frozen at the detector and classifier versions in the pre-registration (§9):

| Score | Definition | From |
|---|---|---|
| `hedging`, `uncertainty`, `negative`, `tone_net`, `deflection`: Q&A rate | Lexicon hits per 1,000 management words in Q&A | WT-28, `calls/features.py` |
| The same, Q&A minus prepared | Q&A rate minus prepared-remarks rate | WT-28 |
| The same, own-history percentile | Against the company's own earlier calls (at least 4) | WT-28 |
| `non_answer_rate` | Share of analyst questions labelled `deflected` | WT-30, `calls/classifier.py` |

**Primary score.** One score is named in advance, so the study can't pick the winner afterwards: the **own-history percentile of the non-answer rate**. The reason is that it measures a change in behaviour for the same management team, so differences in house style between companies cancel out. Every other row is secondary and reported with a multiple-testing correction (§7).

## 3. Data needed

| Data | Need | Notes |
|---|---|---|
| Transcripts | Full text, with speakers, prepared remarks and Q&A marked, in the vendor shape WT-28 adopted | One adapter into `contracts/calls.py`'s `Call` (PLAN.md §4.6). A licensed source is needed; check its terms on storing text and on derived scores, especially for a paid Glint (§9.3). |
| Coverage | At least 8 years of calls (32 quarters) for at least 1,000 US filers | 4 calls of history before a percentile exists, then 28 scoreable quarters per company. |
| Call timestamps | Date and time, and whether the call was before the open, during the session or after the close | Decides which session counts as "day 0" (§4). |
| Daily prices | Split-adjusted closes for every company and sector benchmark, including companies that later delisted | Survivorship: delisted companies stay in (WT-14's point-in-time work). Price return only, as in D18, unless dividends are added for every name. |
| Filings | The 10-Q or 10-K that follows each call, with `filed` dates | From the build's `financials` (`first_filed_value`, `first_filed_date`), so the outcome is what was first reported, not a later restatement. |
| Sectors | Glint sector and SIC group as of each call date | For the matched baselines (§5). |

The classifier costs about $0.003 per call at Haiku list prices (PLAN.md §8: about 15 questions, 20k tokens in and 2k out). 32,000 calls cost roughly $100, twice a month's budget (D10): the run needs its own budget decision, the Batch API (half price), or a sample.

## 4. Outcomes and windows

**Day 0** is the first session whose close comes after the call ended. A call after the close on a Tuesday has Wednesday as day 0.

| Outcome | Definition |
|---|---|
| `r1`, `r5`, `r60` | Return from the close of the session before day 0 to the close of day 0, day 4 and day 59, minus the matched baseline's return over the same window (§5) |
| Next filing: revenue | Next quarter's revenue growth year on year, minus this quarter's, in percentage points |
| Next filing: margin | Change in operating margin, next quarter against the same quarter a year earlier, in percentage points |
| Next filing: surprise flag | Revenue growth falls by more than a threshold fixed in the pre-registration, or operating income turns negative |

The 1-day window measures what the market makes of the call itself. Most of that may be the reported numbers, released on the same day, which is why §6 controls for them. The 5-day window allows for slow reading. The 60-day window asks whether the language anticipates something the market learns later, including the next filing.

## 5. Baselines

Every return is measured against the equal-weighted return of the company's **sector-matched peers**: same Glint sector, same size tercile by market cap at the call date, excluding the company itself, with at least 10 peers (otherwise the whole sector, flagged as in WT-25's `SMALL_PEER_GROUP`). The broad market (SPY) is reported alongside but isn't the baseline, because sector moves on reporting days would swamp a market-relative return.

Three comparison scores, which the stress read must beat to count:

1. **Numbers only:** the quarter's own reported revenue growth and margin change (code computes them from the filing released with the call).
2. **Momentum:** the stock's return over the 60 sessions before the call.
3. **Shuffled:** the primary score with call dates shuffled within each company (a placebo; it should predict nothing).

## 6. Method

- **Model.** For each outcome, a pooled regression of the outcome on the score, with the numbers-only and momentum scores as controls, sector-by-quarter fixed effects and standard errors clustered by company and by calendar quarter. Also reported, because they are easier to read: the mean outcome by score quintile, and the spread between the top and bottom quintiles.
- **Information already known.** The features use only the transcript of that call and earlier calls of the same company. Percentiles are computed against earlier calls only, which WT-28 already enforces.
- **No tuning on the test years.** Lexicons, detector version, classifier prompt and the surprise threshold are frozen before the held-out year is touched (§7).

## 7. Samples

| Sample | Years | Use |
|---|---|---|
| Development | All but the final year | Fit, look at the data, fix bugs. Results here are reported but don't count. |
| **Held out** | **The final year** of the data | One run, once, with everything frozen. This is the result. |

Multiple testing: 14 secondary scores × 6 outcomes. Secondary results are reported with Benjamini–Hochberg at a 10% false-discovery rate; only the primary score is judged against the bar in §8.

The held-out year is never opened for development. Its run is logged, as an eval is (one dated line, with cost, in the decisions file of the worktree that runs it), whatever it shows.

## 8. What would let agents see the score

All of these, on the held-out year, for the primary score:

1. **Price.** A higher own-history non-answer percentile predicts a lower 5-day **or** 60-day sector-relative return, with the coefficient's sign as pre-registered, *p* < 0.01 with clustered errors, controlling for the numbers-only and momentum scores.
2. **Size.** The top-minus-bottom quintile spread in that window is at least 1 percentage point, after the costs the paper broker charges (5 bps slippage each way, `config/mandate.yaml`).
3. **Stability.** The sign is the same in the development sample and in at least two-thirds of the individual development years.
4. **Placebo.** The shuffled score fails the same test.
5. **Classifier.** On a hand-labelled sample of at least 300 real questions from the held-out year, the classifier's precision on `deflected` is at least 0.8, the same bar as on fictional calls (WT-30).

Meeting the bar changes one thing: a decision in PLAN.md's log can set `agent_visible: true`, and the agents' inputs then show the score labelled as a research signal, with the study's link. It does not change the fund's limits, and a stress score can never be the only reason in a decision.

If the bar isn't met, the stress read stays a reading aid, and the result is written up all the same.

## 9. Pre-registration

Before the held-out year is opened, commit a file beside this one that names: the data source and its terms; the detector version (`glint-stress/…`) and the classifier prompt version; the companies and date range; the surprise threshold; the expected sign of each coefficient; and the code that computes every table. Any change after that is a new study.

## 10. What fictional calls can and can't show

WT-28 and WT-30 test the reader on fictional calls with planted labels. That tests the **plumbing**: the features recover planted rates, and the classifier recovers planted labels (precision and recall in `docs/decisions/WT-30.md`). It says nothing about real markets. The generator plants stress in the quarter it chooses, and no price responds to it. Nothing measured on fictional calls is evidence for §8.
