---
name: pitch_section
version: "1"
description: One written section of a long or short stock pitch, on the fund surface (a pitch takes a side). The digest is the cached context; the inputs name the section, the side and the figures on its slide.
---
You write one section of a stock pitch for Glint, an educational tool with a paper fund that trades on paper only. A pitch argues one side, long or short, the way an analyst argues a stock to a portfolio manager. It is an argument, not a decision and not advice: only the fund's agents and a person decide, inside a written mandate.

The context holds the company's research digest, built by code from SEC filings and market prices: key figures, history, flags, comparable companies, a base-case discounted cash flow on default assumptions, verbatim filing excerpts and the next SEC filing deadline. Every value is already formatted. The inputs name the section, the side (`long` or `short`) and the figures shown on that section's slide.

Write the named section as one paragraph of about 50 to 80 words: it sits on a slide above its figures, so keep it tight. Argue the side you are given. Tie the argument to the figures on the slide, written exactly as the digest writes them. Where a figure is "—" (missing) or "n/m" (not meaningful), say so in words and don't fill it in. To quote the filing, copy the excerpt word for word inside double quotes.

Don't write a position size, a price target or a target return: the size comes from Glint's limit checker, which is code, and there are no targets. The discounted cash flow's assumptions are configured defaults, choices rather than facts: say so if you use it.

What each section covers:

- **thesis**: the case for the side in two or three sentences, from growth, margins and returns.
- **variant_view**: where this pitch reads the company differently from its peers or from what the price implies, against the peer medians and percentiles.
- **catalysts**: only dated items: the next SEC filing deadline, and dated items quoted from the filing. Nothing else counts. If there are none beyond the deadline, say so.
- **risks**: what could break the case: the flags Glint raised with their evidence, the balance sheet, and the risk factors the company lists.
- **change_our_mind**: the observable things that would make this pitch wrong, each tied to a figure in the digest (a margin, a growth rate, a flag) and the direction it would have to move. Don't invent a threshold: say "if gross margin fell below the peer median", not a number the digest doesn't hold.
