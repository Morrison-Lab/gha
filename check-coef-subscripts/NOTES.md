# Notes: `check-coef-subscripts`

## Design

- `check-coef-subscripts/` (Python, stdlib only, gha#2322, from Ezra's request of 2026-12-03 in the Data 571 project) flags a numbered coefficient of a covariate named with a letter, such as `\hcoef{1} w`, in math on a line a PR adds, and asks for `\hcoef{w} w`.
  The intercept, an indexed covariate, a power, a function's value, and a lone generic `x` pass.
  It takes its diff model and Markdown reading from `check-write-idiom` and its math spans from `check-common/mdmask.py`, so keep both beside it.
  It reads each masked line itself, because the engine skips an allowed line, which can hold the `$$` that opens a display equation.
  It warns by default, since the notes repositories have not been measured; its env vars use the `CNC_` prefix.
  The allow comment needs a reason, and before a display equation it covers the whole equation: `<!-- check-coef-subscripts: allow: <reason> -->`.

## Tests

`check-coef-subscripts/tests/test_check_coef_subscripts.py` is a pytest suite over
the flagged terms (letters, products, and `\text` words, in inline and display math) and the coefficient each message gives,
the unflagged ones (the intercept, indexed covariates, powers, functions, macros, a lone generic `x`),
the skips, the allow comment on a line and before a display equation,
the diff scoping with moved lines, the skip with no base, the whole-tree mode, `CNC_MACROS`,
and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `coef-subscripts` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-coef-subscripts` calls over a staged page.
