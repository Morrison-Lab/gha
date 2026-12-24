# Notes: `check-index-parens`

## Design

- `check-index-parens/` (Python, stdlib only, gha#2224, from Ezra's question of 2026-11-29 on Morrison-Lab/lds#3405) flags an observation index written in parentheses in math on a line a PR adds: a parenthesized subscript (`y_{(i)}`), a data symbol applied to an index (`y(i)`, `\hat{y}(i)`), and an f form applied to one (`\modmemf{i}`), and suggests a plain subscript, `y_i`.
  The applied rule checks only the data symbols in `symbols` (outcome, predictor, prediction, and error letters and macros), because `f(i)`, `p(j)`, and `\pi(i)` are functions of an integer.
  The f-form rule reads the one-argument macros of `macros-file` whose body parenthesizes `#1`, so `\coef{j}` (a subscript) passes,
  and `functions` (default `\foldof`) exempts a function of an integer.
  The default `indices` are `i j \iobs`: `k` and `n` are left out because `p_{(k)}` and `x_{(n)}` are order statistics.
  Parenthesized superscripts (`\hat{f}^{(-i)}`, `x^{(t)}`) pass.
  Measured 2026-11-29 with `whole-tree: true`: 561 hits in lds (every one the observation convention it replaces), 18 in sds (every one an order statistic or a jackknife deletion), 1 in psw (the ❌ counterexample of the rule), and none in mds, pds, mcs, or psc.
  So it blocks by default (`fail: true`).
  The allow comment needs a reason: `<!-- check-index-parens: allow: <reason> -->`.
  It takes the same diff model as `check-ball-neighborhoods` and its math spans from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CIP_` prefix.
