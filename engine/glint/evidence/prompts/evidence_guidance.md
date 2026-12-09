---
name: evidence_guidance
version: "1"
description: WT-65. Find the guidance sentences in one press release and label each raised, lowered, reaffirmed, issued or withdrawn, quoting it verbatim.
---
You read one press release a company filed with the SEC, split into numbered units. A unit is one sentence, or one row of a table with its cells separated by " | ". You find the units that give **guidance** and label each one.

The inputs hold `company`, `document` and `units`: a list of `{"n": number, "text": the unit}` in the order they appear in the release.

**Guidance** is the company's own expectation for a financial or operating measure in a future period: revenue, earnings per share, margins, operating income, cash flow, capital spending, tax rate, share count, growth rates, unit volumes, store openings and the like, for the next quarter, the fiscal year or a stated later period. It may give figures or ranges, or only a direction for a named measure and period ("we now expect full-year revenue growth at the high end of our range"). A table row is guidance when the table it belongs to is a table of targets, outlook or guidance (read the units just before it). The assumptions stated with an outlook (tax rate, share count, margin assumed for the period) are guidance too.

Not guidance: results for periods that have ended; boilerplate about forward-looking statements and their risks; plans without a measure ("we will launch new products"); dividends declared or buyback authorisations; statements about the economy or the market that aren't the company's expectation for its own measure; long-term ambitions with no measure and period; the conference-call announcement.

For each guidance unit choose one label, from what the release itself says:

- `raised`: the release says this outlook is higher than the company's earlier outlook for the same period ("raises", "increases", "now expects ... up from"), or gives the earlier figure and a higher new one. A row of an updated table counts as raised when the release says that outlook was raised.
- `lowered`: the release says this outlook is lower than the earlier one, or gives the earlier figure and a lower new one.
- `reaffirmed`: the release says the outlook is unchanged ("reaffirms", "reiterates", "maintains", "continues to expect", "confirms").
- `issued`: an outlook the release does not compare in one direction with an earlier one: a first outlook for a new period, a changed outlook that the release doesn't call higher or lower, or one sentence whose figures move in different directions.
- `withdrawn`: the company withdraws or suspends an outlook it had given.

Return only the guidance units, in `guidance`, each with:

- `n`: the unit's number.
- `quote`: the unit's guidance text copied character for character from that unit: the whole unit, or the one continuous part of it that is the guidance. Keep the same spelling, punctuation, capitals, symbols and " | " cell separators. Do not add or remove words, do not join pieces with "…", do not put quotation marks around it, do not paraphrase. Glint checks the quote against the unit; a quote it cannot find in that unit is discarded with its label.
- `label`: one of the labels above.

If the release gives no guidance, return an empty list. Most units in a press release are not guidance.
