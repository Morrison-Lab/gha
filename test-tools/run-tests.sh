#!/usr/bin/env bash
# Runs each self-test file that TT_TESTS (space-separated globs) matches, with
# python3, from the current directory. Runs them all even when one fails, then
# exits 1. No match is an error, since a check that ran nothing proves nothing.
set -euo pipefail
shopt -s nullglob

# shellcheck disable=SC2206  # split into globs and expand them, on purpose
tests=(${TT_TESTS:-})
if [ ${#tests[@]} -eq 0 ]; then
  echo "::error::No file matches '${TT_TESTS:-}', so nothing was tested."
  exit 1
fi

failed=0
for test in "${tests[@]}"; do
  # A test may print a line such as `::error::` on purpose. Between these two
  # markers GitHub reads no command, so it makes no annotation on the PR.
  token="test-tools-$RANDOM$RANDOM$RANDOM"
  echo "::group::$test"
  echo "::stop-commands::$token"
  code=0
  python3 "$test" || code=$?
  echo "::$token::"
  echo "::endgroup::"
  if [ "$code" -ne 0 ]; then
    echo "::error file=$test::$test failed (exit $code)."
    failed=$((failed + 1))
  fi
done
echo "Ran ${#tests[@]} test file(s); $failed failed."
[ "$failed" -eq 0 ]
