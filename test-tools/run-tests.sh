#!/usr/bin/env bash
# Runs each self-test file that TT_TESTS (globs, separated by spaces or line
# breaks) matches, with python3, from the current directory. Runs them all even
# when one fails, then exits 1. A glob that matches nothing is an error, since a
# renamed folder would otherwise drop its tests with nothing red.
set -euo pipefail
shopt -s nullglob globstar

# shellcheck source-path=SCRIPTDIR source=../check-common/command_names.sh
source "$(dirname "${BASH_SOURCE[0]}")/../check-common/command_names.sh"

read -rd '' -a globs <<< "${TT_TESTS:-}" || true  # read returns 1 at the end of the text
if [ ${#globs[@]} -eq 0 ]; then
  echo "::error::The \`tests\` input is empty, so nothing was tested."
  exit 1
fi
tests=()
for glob in "${globs[@]}"; do
  # shellcheck disable=SC2206  # expand the glob, on purpose
  matches=($glob)
  if [ ${#matches[@]} -eq 0 ]; then
    echo "::error::No file matches '$glob', so its tests did not run."
    exit 1
  fi
  tests+=("${matches[@]}")
done

failed=0
for test in "${tests[@]}"; do
  refuse_command_name "$test"
  echo "::group::$test"
  code=0
  # A test may print a line such as `::error::` on purpose; it makes no annotation.
  without_commands python3 "$test" || code=$?
  echo "::endgroup::"
  if [ "$code" -ne 0 ]; then
    echo "::error file=$(escape_property "$test")::$test failed (exit $code)."
    failed=$((failed + 1))
  fi
done
echo "Ran ${#tests[@]} test file(s); $failed failed."
[ "$failed" -eq 0 ]
