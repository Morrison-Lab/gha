#!/usr/bin/env bash
# A file name that holds a workflow command must not run it (gha#2930).
# Run with: bash spellcheck/tests/test-command-names.sh   (needs {spelling})
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

# The lines of a log that GitHub would run and that hold the text INJECTED.
# The spellcheck's own annotations hold it too, after the command.
obeyed() {
  awk '
    token != "" { if ($0 == "::" token "::") token = ""; next }
    /^::stop-commands::/ { token = substr($0, 18); next }
    /^[ \t]*::warning::INJECTED/ || (/##\[/ && !/^::/) { print }
    END { if (token != "") print "the commands were never turned on again" }
  ' "$1"
}

# Run the spellcheck on a package and check its exit status and its log.
check_log() {
  local case_name="$1" expected="$2" status=0
  shift 2
  "$@" > "$work/log" 2> "$work/errors" || status=$?
  # The log is never printed: GitHub would run the commands in it.
  if [ "$status" -ne "$expected" ]; then
    echo "FAIL: the $case_name case ended with status $status, not $expected" >&2
    exit 1
  fi
  if ! grep -q INJECTED "$work/log"; then
    echo "FAIL: the $case_name case never printed the name, so it proves nothing" >&2
    exit 1
  fi
  if [ -s "$work/errors" ] || [ -n "$(obeyed "$work/log")" ]; then
    echo "FAIL: the $case_name case can run the command in a name" >&2
    exit 1
  fi
}

for stem in $'a\n::warning::INJECTED' 'a##[warning]INJECTED'; do
  for part in vignettes man; do
    package="$work/$part"
    rm -rf "$package"
    if [ "$part" = vignettes ]; then
      bash "$here/make-fixture.sh" "$package" --vignette-typos > /dev/null
      mv "$package/vignettes/first.Rmd" "$package/vignettes/$stem.Rmd"
      expected=1
    else
      bash "$here/make-fixture.sh" "$package" > /dev/null
      mv "$package/man/add.Rd" "$package/man/$stem.Rd"
      printf '\\foo{sum}\n' >> "$package/man/$stem.Rd"
      expected=0
    fi
    check_log "$part" "$expected" Rscript --vanilla "$here/../spellcheck.R" "$package"
  done

  # R cannot move an excluded file from one file system to another, and warns.
  if [ "$(stat -c %d /dev/shm 2> /dev/null)" != "$(stat -c %d "$work")" ] && [ -w /dev/shm ]; then
    bash "$here/make-fixture.sh" "$work/moved" --vignette-typos > /dev/null
    mv "$work/moved/vignettes/first.Rmd" "$work/moved/vignettes/$stem.Rmd"
    check_log "failed move" 1 env TMPDIR=/dev/shm Rscript --vanilla "$here/../spellcheck.R" "$work/moved" 'vignettes/a*'
    rm -rf "$work/moved"
  else
    echo "Skipped the failed-move case: /dev/shm is not a second file system here."
  fi
done
echo "All spellcheck name tests passed."
