# Glint: the plan, simply

**Your personal agentic hedge fund.**

Glint today finds companies. It sifts every US company that files with the SEC (the US markets regulator), shows why each one passed your filters, and links every number to the filing it came from.

The plan turns it into a pretend hedge fund. AI agents research companies, pitch trades, argue about them, and run a portfolio of $1,000,000 in paper money. Every decision is written down with its reasons, so you can see whether the agents are any good. No real money is involved at any point.

## The rules we agreed

- Numbers come from company filings, market prices and calculations in code. The AI never makes up a number.
- The AI writes and argues. Hard limits, like "no more than 15% of the fund in one company", are enforced by code, and no agent can talk its way past them.
- Research pages ask questions. Only the paper fund makes buy and sell decisions.
- Everything the agents do is recorded, and records are never edited afterwards.
- In its first version the fund only buys. It doesn't bet on prices falling.
- Earnings-call transcripts are made up for now, about made-up companies, and labelled that way everywhere.
- The look stays forest green and sand, with the dark "Night" theme as the default.
- AI spending is capped at $50 a month while we build. A full run on one company costs about 35 cents. Tests cost nothing.

## The steps

Some of these get built side by side. This is the order in which you'll be able to use them.

1. **Groundwork.** Set up the plumbing so the later steps can be built at the same time without getting in each other's way. Nothing changes on screen.
2. **A trustworthy base.** Fix the data problems an AI would trip over: companies filed under the wrong sector, extreme numbers that need a second look, gaps in the data that aren't obvious. Daily prices get stored with the rest of the data. The connection to the AI gets built, with its spending cap and its fact-checking.
3. **The new look.** The dark Night design and a new layout with a menu down the left. Then the screener and the company pages are rebuilt, with price charts you can drag across, comparisons with the S&P 500, and saved screens.
4. **Research reports.** Open a company and get a report: what the business does, its numbers, a valuation you can adjust, the case for and against, and the risks. Every number shows where it came from.
5. **Pitch decks.** Turn a report into a pitch, either to buy the stock or to bet against it, and export it to PowerPoint or PDF.
6. **Earnings-call reader.** It reads the made-up transcripts and highlights hedging (vague, non-committal wording) and questions that weren't answered. It's a reading aid; the agents don't use it.
7. **The paper fund and the agent room.** $1,000,000 of pretend money. An analyst, a risk manager and a portfolio manager, all AI, debate each trade, and you approve or reject it. You see the positions, profit and loss against the S&P 500, risk numbers, and a log of every decision and how it turned out.
8. **Autonomous mode.** The agents trade the paper fund on their own. It can be switched on only after about three months of you approving trades, with at least 20 of them reviewed. It switches itself off if the fund falls 15% from its high.

## Not happening now

- Real money. There's a checklist of what would have to be true first, and it's long.
- A trading algorithm, and back-testing (trying a strategy on past data). Both need historical data in a form Glint doesn't have yet.
- Buying real transcripts. We'll decide later.
- Accounts, payments and hosting. Glint is built so these can be added if it goes public, but none of them are built now. Going public would also mean paying for a licence to show price data to other people.

## What you'll need to do

- Put an Anthropic API key in `.env`, and set a $50 monthly limit in the Anthropic Console.
- Review each step when it's ready, and check a few numbers against the filings yourself, as you do now.
- Later: decide whether to buy transcripts, and whether Glint goes public.

## How the work gets done

The same way as v0.1. Each piece is built on its own branch, tested, reviewed, and merged only when it works, with at most three pieces in progress at once. `PLAN.md` is the detailed version: every piece, the order, and how we'll know each one is finished.
