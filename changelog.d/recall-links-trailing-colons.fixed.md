- **`check-recall-links` now reads a div whose opening line ends in colons**
  (#3342).
  Pandoc opens a div on `::: {.recall} :::`, but the check skipped that line.
  So a recall div written that way could lack its link unnoticed.
  Any other div written that way inside a recall div could end the recall div early,
  which reported a recall div whose link came later.
  The check also uses the recall-div pattern
  that `check-term-links` and `check-informal-definitions` share.
