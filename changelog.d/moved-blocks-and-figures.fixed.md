- **Splitting a page no longer fails eight more checks over its old text.**
  `check-self-reference` passes over a line that only moved.
  `check-definition-equations`, `check-definition-expectation`,
  `check-results-in-remarks`, `check-result-definition-links`,
  and `check-corollary-sources` pass over a div that moved whole,
  and `check-code-messages` a call that moved with the code around it.
  `check-figure-placement` passes over a figure
  that a new `include` line brings in
  when no more pages have the same finding than at the merge base.
  A block that changed while it moved, a copy of one,
  and a figure parted from its citation are still reported.
  Found on Morrison-Lab/rme#1624,
  where 43 findings on moved text failed the content checks.
