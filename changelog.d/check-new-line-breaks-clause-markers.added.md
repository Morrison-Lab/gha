- **`check-new-line-breaks`: a `clause-markers` input warns on a line that holds two clauses.**
  The check reads a semicolon as a clause end, so `x is even, so y is odd` on one line passed,
  and the AI review then asked for the break by hand.
  With `clause-markers: true`, a line that carries on past a word that opens a clause
  (such as `because`, `when`, or `, so`) gets a warning.
  `clause-marker-min-before` (default 20) sets how much visible text must come first.
  It is off by default and never fails a run (gha#2203).
