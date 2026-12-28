#!/usr/bin/env bash
# Give this job an R library of its own, on a runner that already has R.
# r-lib/actions/setup-r does so when it runs. r-lib/actions/setup-r-dependencies
# cannot wait for the lock of with-r-install-lock.sh, so without a library of
# its own the job would install where the runner's other jobs do (gha#1424).
#
# R reads one user environment file when it starts, and what that file says wins
# over the environment. A self-hosted runner's ~/.Renviron often names the
# shared library, so the job gets a copy of the file that names its own. R skips
# an empty value there, so R_LIBS is set to the library too, not cleared.
#
# Usage: use-job-r-library.sh [PROJECT_PATH]
# Reads RUNNER_TEMP, and writes R_LIBS, R_LIBS_USER, and R_ENVIRON_USER to
# GITHUB_ENV.
set -euo pipefail

project="${1:-.}"
library="$RUNNER_TEMP/Library"
environ="$RUNNER_TEMP/job.Renviron"
mkdir -p "$library"

# The file can hold tokens, so only this user may read the copy.
umask 077
: >"$environ"
for file in "${R_ENVIRON_USER:-}" "$project/.Renviron" "$HOME/.Renviron"; do
  if [ -f "$file" ]; then
    cat -- "$file" >"$environ"
    break
  fi
done
printf '\nR_LIBS=%s\nR_LIBS_USER=%s\n' "$library" "$library" >>"$environ"
printf '%s\n' "R_LIBS=$library" "R_LIBS_USER=$library" "R_ENVIRON_USER=$environ" >>"$GITHUB_ENV"
