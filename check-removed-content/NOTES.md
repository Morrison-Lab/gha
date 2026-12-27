# Notes: `check-removed-content`

## Design

- `check-removed-content/` (Python, stdlib only) takes its git calls, flag reader, and path decoding from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  It keeps its own diff parser, because that also collects the removed lines with their old line numbers.
- `dropped_formulas.py` beside it finds the formulas of code comments and plot labels (gha#2841).
  Math in the text was tried with the same matching over 250 merges of rme and left out:
  most findings were math rewritten in another form, which the letters-free comparison cannot tell from a loss.
- `lost_items.py` beside it finds the ids, functions, and code files that a change removes (gha#1211).
  It searches the whole tree at HEAD with one `git grep`, not only the changed files, because a second definition elsewhere keeps an id or a function alive.
  A renamed id is reported on purpose: a page's ids are addresses that other sites link to.
