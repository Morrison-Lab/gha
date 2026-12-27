# Notes: `test-tools`

## Design

- `test-tools/` (Bash, gha#3075) runs a caller's self-test files with `python3`: five notes sites kept tests in `tools/tests/` that no workflow ran.
  It started as a workflow of mds's own (mds#1065).
- A glob that matches nothing is an error, even beside one that matches,
  since a renamed folder would otherwise drop its tests with nothing red.
- Each test runs under `without_commands` from `check-common/command_names.sh`, so keep `check-common` beside it.
  A self-test often feeds its tool bad input and prints the tool's `::error::` line,
  and an annotation gate would fail the pull request on it.
- It runs plain scripts, not `pytest`, because that is how the sites' tests are written.

## Tests

`test-tools/tests/test_run_tests.py` is a pytest suite over throwaway folders:
a passing run, a failing test beside a passing one, a muted `::error::` line, a file name that holds a command, no match, several globs,
the folder the tests run in,
and that the reusable workflow passes on every input of `action.yml` with the same default.
CI runs it in the `test-tools` job in `_selftest.yml`, followed by real `uses: ./test-tools` calls.
