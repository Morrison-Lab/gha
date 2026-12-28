- **`check-undefined-notation` reads `(shorthand: $X_i\ \iid$)` as an
  introduction** (#2419).
  "shorthand:" now counts as notation prose, as "shorthand for" did.
  When a plain letter opens the math of a notation-prose line,
  the first semantic macro in it counts in the macros mode and at the head of a diff.
  On pds with mcs and mds as prerequisites, the macros mode drops from
  69 to 67 macros (`\iid` and `\ciid`).
