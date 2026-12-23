- **Eight more checks pass over text that a pull request only moves or relinks** (#2469):
  `check-bare-yes-no`, `check-base-r-tabs`, `check-code-fold`, `check-def-title-synonyms`,
  `check-extracted-lemmas`, `check-heading-titles`, `check-informal-definitions`,
  and `check-key-equations-displayed`.
  Splitting a page no longer reports its old prose as new.
  `check-code-fold` passes a chunk only when the whole chunk moved,
  and `check-bare-yes-no` an answer only when the line above it moved too,
  since `#| code-fold: false` and "Yes." read the same everywhere.
  A line that lost a link still counts as new.
- **Four checks of where a line stands still read a moved line,
  and now pass over one whose links or spelling alone changed** (#2469):
  `check-exercise-before-result`, `check-heading-levels`, `check-heading-siblings`,
  and `check-restated-results`.
  A move can bring in the fault they look for.
  `check-common/diffscope.py` holds the two rules, as `new_lines` and `placed_lines`.
