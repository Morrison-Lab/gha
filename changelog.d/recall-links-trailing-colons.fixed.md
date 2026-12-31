- **`check-recall-links` now reads a recall div whose opening line ends in colons**
  (#3342).
  Pandoc opens a div on `::: {.recall} :::`, but the check skipped that line,
  so a recall div written that way could lack its link unnoticed,
  and the div's closing fence ended the div around it instead.
  The check also uses the recall-div pattern
  that `check-term-links` and `check-informal-definitions` share.
