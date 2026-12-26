#!/usr/bin/env bash
# Tests for warn-refused-upload.sh: it warns only for a private repository with no token.
set -euo pipefail

script="$(cd "$(dirname "$0")/.." && pwd)/warn-refused-upload.sh"
failures=0

check() { # label, REPO_PRIVATE, CODECOV_TOKEN, whether it warns
  local out got=no
  out="$(REPO_PRIVATE="$2" CODECOV_TOKEN="$3" bash "$script")"
  case "$out" in *"::warning "*CODECOV_TOKEN*) got=yes ;; esac
  if [ "$got" = "$4" ]; then
    echo "ok: $1"
  else
    echo "FAIL: $1 (warned: $got, expected: $4)"
    failures=$((failures + 1))
  fi
  # A token must never reach the log.
  if [ -n "$3" ] && [[ "$out" == *"$3"* ]]; then
    echo "FAIL: $1 printed the token"
    failures=$((failures + 1))
  fi
}

check "private, no token" true "" yes
check "private, with a token" true abc123 no
check "public, no token" false "" no
check "visibility unknown, no token" "" "" no

echo "$failures failure(s)"
[ "$failures" -eq 0 ]
