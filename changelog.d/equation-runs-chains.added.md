- `check-equation-runs` now also warns about a row of math that chains two or more equals signs,
  such as `$a = b = c$` (gha#1037).
  The new `chains` input takes `warn` (the default), `fail`, or `off`.
