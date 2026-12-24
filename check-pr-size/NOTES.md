# Notes: `check-pr-size`

## Design

- `check-pr-size/` (Python, stdlib only) takes its git, listing, and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  It keeps its own `git check-attr` call, because that feeds the paths on standard input.
