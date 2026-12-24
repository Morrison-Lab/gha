# Notes: `check-hardcoded-values`

## Design

- `check-hardcoded-values/` (Python, stdlib only, gha#2334) flags a number typed into the prose of a page whose code could compute it, on a line a PR adds, since such a number belongs in the prose as inline code.
  Rule `typed-result` reports a decimal with `min-significant-digits` (default 3) or more significant digits outside math, on a page that runs code: the file or a file in its include tree holds an `{r}`, `{python}`, or `{julia}` chunk.
  Rule `assigned-literal` reports a number equal to a literal the code assigns at the start of a statement, read from the chunks of the file, of the files it includes and of the files that include it, the files those chunks `source()`, and `#| file:` files.
  A sibling's code is not read, and a value with one significant digit or an integer below `min-integer` (default 10) is not compared: the first design read both and gave 492 findings in lds, most of them coincidences.
  Measured 2026-12-21 with `whole-tree: true` over lds `chapters/`: 30 `typed-result` and 46 `assigned-literal` findings in 40 files, mostly real but each a judgment call, so it is warn-only by default (`fail: false`).
  The allow comment needs a reason, on the line or the line before: `<!-- check-hardcoded-values: allow: <reason> -->`.
  It takes its git, diff, and file helpers from `check-common/diffscope.py` and its masking and math spans from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CHV_` prefix.
