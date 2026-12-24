# Notes: `check-serial-comma`

## Design

- `check-serial-comma/` (Python, stdlib only) takes its git calls and diff parser from `check-common/diffscope.py` and its comment stripping from `check-common/mdmask.py` (gha#1856), so keep `check-common` beside it.
