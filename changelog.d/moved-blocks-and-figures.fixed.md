- **Splitting a page no longer fails eight more checks over its old text.**
  `check-self-reference` passes over a line that only moved.
  `check-definition-equations`, `check-definition-expectation`,
  `check-results-in-remarks`, `check-result-definition-links`,
  and `check-corollary-sources` pass over a faulty div that moved whole,
  and `check-code-messages` a call that moved with the code around it.
  `check-figure-placement` passes over a figure
  that moved, or that a new `include` line brings in,
  when no more pages have the same finding for it than at the merge base.
  For all but `check-self-reference`, these are still reported:
  a block that changed while it moved, and a second copy of one.
  `check-figure-placement` now also reports a figure
  moved to a page that never cites it.
  Found on Morrison-Lab/rme#1624,
  where 43 findings on moved text failed the content checks.
