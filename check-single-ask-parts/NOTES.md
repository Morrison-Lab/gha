# Notes: `check-single-ask-parts`

## Design

  `check-single-ask-parts/` (Python, stdlib only, gha#1278) bundles the composite action, script, and pytest suite
  for flagging a part of an exercise div (`#exr-`), meaning a list item or paragraph outside its `.sol` div, that holds two or more imperative asks;
  it takes the same diff model and is warn-only by default (`fail: false`) because it is a heuristic (Ezra, 2026-10-27);

- `check-single-ask-parts/` (Python, stdlib only) takes its git, diff, file, and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
