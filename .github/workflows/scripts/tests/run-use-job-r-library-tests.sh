#!/usr/bin/env bash
# Tests for scripts/use-job-r-library.sh (gha#1424): the job's library wins over
# the one that the runner's Renviron names, and the file's other settings stay.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/home" "$tmp/project" "$tmp/shared" "$tmp/temp"
library="$tmp/temp/Library"
environ="$tmp/temp/job.Renviron"

# Runs the script without the caller's R settings, plus any NAME=value given.
use_library() {
  : >"$tmp/env"
  env -u R_LIBS -u R_LIBS_USER -u R_LIB_FOR_PAK -u R_ENVIRON_USER HOME="$tmp/home" \
    RUNNER_TEMP="$tmp/temp" GITHUB_ENV="$tmp/env" "$@" \
    bash "$root/scripts/use-job-r-library.sh" "$tmp/project"
}
fail() { echo "FAIL: $1"; exit 1; }

# No Renviron at all.
use_library
[ -d "$library" ] || fail "no library"
# setup-r-dependencies installs pak into R_LIB_FOR_PAK (gha#3110).
for line in "R_LIBS=$library" "R_LIBS_USER=$library" "R_LIB_FOR_PAK=$library" "R_ENVIRON_USER=$environ"; do
  grep -qxF "$line" "$tmp/env" || fail "$line not exported"
done

# The home file has no final newline, as an editor can leave it.
printf 'FOO=home\nR_LIBS=%s\nR_LIBS_USER=%s' "$tmp/shared" "$tmp/shared" >"$tmp/home/.Renviron"
use_library
grep -qx 'FOO=home' "$environ" || fail "the home file's settings were lost"
[ "$(tail -n 3 "$environ")" = "R_LIBS=$library"$'\n'"R_LIBS_USER=$library"$'\n'"R_LIB_FOR_PAK=$library" ] || fail "the job's library is not last"
[ "$(stat -c %a "$environ")" = 600 ] || fail "others can read the copy"
if command -v Rscript >/dev/null 2>&1; then
  seen="$(env R_ENVIRON_USER="$environ" Rscript -e 'cat(.libPaths()[1], Sys.getenv("FOO"))')"
  [ "$seen" = "$library home" ] || fail "R uses $seen"
fi

# R reads a project's file instead of the home one, and R_ENVIRON_USER before both.
echo 'FOO=project' >"$tmp/project/.Renviron"
use_library
grep -qx 'FOO=project' "$environ" || fail "the project's file was not used"
if grep -q 'FOO=home' "$environ"; then fail "two files were joined"; fi
echo 'FOO=named' >"$tmp/named"
use_library R_ENVIRON_USER="$tmp/named"
grep -qx 'FOO=named' "$environ" || fail "the named file was not used"

# A second run in the same job reads the first run's copy.
use_library R_ENVIRON_USER="$environ"
grep -qx 'FOO=named' "$environ" || fail "a second run lost the settings"
echo "use-job-r-library tests passed"
