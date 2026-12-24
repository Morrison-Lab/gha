# Notes: `check-definite-antecedents`

## Design

- `check-definite-antecedents/` (Python, stdlib only) takes its git, diff, and file helpers from `check-common/diffscope.py` and its code-span pattern from `check-common/mdmask.py` (gha#1856), so keep `check-common` beside it.
