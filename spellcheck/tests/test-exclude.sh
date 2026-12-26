#!/usr/bin/env bash
# `exclude` keeps files out of the check and puts them back as they were, also
# with the temporary directory on another file system (gha#2941). /dev/shm is
# one on a Linux runner.
# Run with: bash spellcheck/tests/test-exclude.sh   (needs {spelling})
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

if [ "$(stat -c %d /dev/shm)" = "$(stat -c %d "$work")" ]; then
  echo "FAIL: /dev/shm is on the same file system as $work, so this test proves nothing" >&2
  exit 1
fi

package="$work/package"
bash "$here/make-fixture.sh" "$package" --vignette-typos > /dev/null
echo "Notes on seroreversion." > "$package/vignettes/notes.txt"
# This relative link leads nowhere while it is out of its directory.
ln -s notes.txt "$package/vignettes/linked.Rmd"
# This one leads nowhere once `first.Rmd` is excluded.
ln -s first.Rmd "$package/vignettes/linked-first.Rmd"
chmod 2770 "$package/vignettes"
cp -a "$package" "$work/before"

# Each entry's path, type, mode, and link target.
entries() { (cd "$1" && find . -printf '%P|%y|%m|%l\n' | sort); }

# Usage: check <expected status> <exclude>
check() {
  local status=0
  (cd "$package" && TMPDIR=/dev/shm Rscript --vanilla "$here/../spellcheck.R" "$path" "$2") || status=$?
  if [ "$status" != "$1" ]; then
    echo "FAIL: exclude '$2' at path '$path' exited $status, not $1" >&2
    exit 1
  fi
  if ! diff -r "$work/before" "$package" || ! diff <(entries "$work/before") <(entries "$package"); then
    echo "FAIL: exclude '$2' at path '$path' did not put every file back" >&2
    exit 1
  fi
}

for path in . "$package" ../package; do
  check 0 'vignettes/*.Rmd'
  check 0 vignettes
  check 0 'vignettes/first.Rmd, vignettes'
  check 0 'vignettes, vignettes/first.Rmd'
  check 0 'vignettes/*.Rmd, vignettes/.*'
  check 1 vignettes/second.Rmd
  # The second move fails, since a package cannot be moved into itself.
  check 1 'vignettes, .'
done
echo "All exclusion tests passed."
