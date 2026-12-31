- **`check-recall-links` and `check-informal-definitions` now read a div
  that opens with any single word**
  (#3343).
  Pandoc opens a div on `::: recall.x` and `::: .wide`,
  but both checks skipped such a line.
  The end of that div then ended the div around it,
  so `check-recall-links` reported a recall div whose link came later.
  `check-recall-links` now also reads `::: wide:::`,
  and `check-informal-definitions` now also reads `::: {}`.
  A class that only starts with `recall`, such as `recall.x` or `recall:::`,
  no longer counts as a recall div, in these checks or in `check-term-links`.
