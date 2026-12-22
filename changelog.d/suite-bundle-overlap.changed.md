- `check-quarto-website.yml` leaves `check-new-line-breaks`, `check-orphaned-images`,
  `check-typed-output`, and `check-informal-definitions` off by default,
  because `content-checks.yml` runs the same four on what a pull request adds (#2503).
  A repository that calls the suite without `content-checks.yml`,
  or that wants the suite's scan of the whole tree,
  turns them on with `check-<name>: true`.
  Setting only another input of the check, such as `typed-output-fail`, does not turn it on.
- The `content-checks.yml` reference page says when a check keeps its own caller workflow (#2504).
