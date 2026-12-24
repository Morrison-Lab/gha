# Notes: `check-base-r-tabs`

## Design

- `check-base-r-tabs/` (Python, stdlib only) takes its git calls and diff parser from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  It also warns, whatever `fail` says, about a tabset in which two languages draw random numbers and at least one uses its own generator (`random-numbers`, off by default until a repository is measured, gha#2026, rule Morrison-Lab/psw#646).
  `DRAW_RES` lists the calls that draw, per language, and in diff mode one of them must be on an added line.
  The opt-out is `<!-- synced-rng: none: reason -->`.
