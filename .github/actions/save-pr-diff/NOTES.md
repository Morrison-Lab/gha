# Notes: `.github/actions/save-pr-diff`

## Tests

`.github/workflows/scripts/tests/run-save-pr-diff-tests.sh` exercises
`save-pr-diff.sh` offline against stubbed `gh` outcomes, asserting successful diff
saving, empty diff handling, command failure, and partial output cleanup;
mutation tests verify `rm -f` and non-empty `-s` checks are load-bearing.
CI runs it as the `save-pr-diff` job in `_selftest.yml`, calling the
`.github/actions/save-pr-diff` composite action through a real `uses:` step
and asserting a non-empty saved diff path (gha#568).
