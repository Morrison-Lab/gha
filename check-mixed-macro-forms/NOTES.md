# Notes: `check-mixed-macro-forms`

## Design

- `check-mixed-macro-forms/` (Python, stdlib only, from Ezra's pick of "Build it now" on 2026-12-03 in the lds project) flags a div or passage whose math writes one quantity in two forms, such as the average fit as both `\avgfitf` and `\Epredvalf`.
  It reads the forms from `forms-file`, Morrison-Lab/macros' `data/equivalent-forms.csv` by default, one row per form with the macros that write it, so its workflow checks out the macros submodule as `check-fform-paren`'s does.
  A unit is a top-level fenced div, or the lines between one heading or div fence and the next.
  A line, or a whole display equation, that uses both forms states the identity and passes, so a derivation step that applies the definition between the forms is not reported.
  Measured 2026-12-03 with `whole-tree: true` over lds: no hits once display equations count as one statement (two before, both such steps).
  It reports a unit only when a line a PR adds uses one of its forms, takes the moved-line exemption from `check-common/diffscope.py` and its math spans from `check-common/mdmask.py`, and blocks by default (`fail: true`).
  A missing forms file skips with a warning.
  The allow comment needs a reason: `<!-- check-mixed-macro-forms: allow: <reason> -->`.
  Its env vars use the `CMMF_` prefix.
