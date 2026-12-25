# Notes: `check-source-overlap`

## Design

- `check-source-overlap/` (Python) takes its comment stripping from `check-common/mdmask.py` (gha#1856), so keep `check-common` beside it.
  It reads the lines a change adds with `parse_diff` from `check-common/diffscope.py`.
