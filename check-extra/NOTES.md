# Notes: `check-extra`

## Tests

`check-extra/tests/test-check-extra.sh` is a shell+R suite over
`check-extra.R`.
The bash half pins that `action.yml` and
`.github/workflows/check-extra.yml` declare the same
`check-readme-freshness` default -- the gha#303 precedent, because a drift
here would hand a consumer of the reusable workflow a different freshness
gate from a consumer of the composite with nothing red.
The R half pins the decisions that are silent when reversed: an unknown
`check` name is an error, a missing `tests/testthat` or `vignettes/`
inside the combined warnings job is a skip rather than a failure, a
missing `README.Rmd` or `tests/testthat` on the dedicated README /
random-order jobs is a failure, a dirty or untracked `README.md` fails
freshness, `parse_flag` is fail-closed, and a `warning()` in a test file
fails the warnings sweep (when pkgload and testthat are installed).
CI runs it as a step in the `check-extra` job in `_selftest-r-packages.yml`, after
three real `uses: ./check-extra` calls against a generated fixture (one
per check) and before a fourth call against a warning-in-example fixture
that must fail.
The `docs` check then runs twice on a `--roxygen` fixture, which is a git repository of its own:
once with its help page missing, which must fail, and once with the page committed, which must pass.
The fixture is generated at runtime
(`check-extra/tests/make-fixture.sh`).
