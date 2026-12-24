# Notes: `check-simulated-data`

## Design

- `check-simulated-data/` (Python, stdlib only, gha#2025, from psw's "Prefer real data" rule of 2026-11-15) flags a `#exm-` or `#exr-` div, with the solution after it, whose chunks build a data frame from random draws.
  A draw alone, a draw inside a loop, a function, or `replicate()`, a div that reads a dataset, and a div about simulation or resampling pass.
  It loads `check-write-idiom`'s engine, `check-legend-position`'s chunk reader, and `check-one-div-per-subfile`'s div patterns, so keep those directories and `check-common` beside it.
  It warns by default and does nothing in `content-checks`, because no notes repository has been measured.
  The allow comment needs a reason: `<!-- check-simulated-data: allow: <reason> -->`.
  Its env vars use the `CSD_` prefix.

## Tests

`check-simulated-data/tests/test_check_simulated_data.py` is a pytest suite over
each flagged form, each form that passes, the simulation topics, how a div joins its solution,
the allow comment, whose reason is required, long input, the scope,
`main()`'s exit code with `fail` off (the default) or on, the bundle, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `simulated-data` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-simulated-data` calls over a staged page.
