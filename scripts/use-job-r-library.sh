#!/usr/bin/env bash
# Give this job an R library of its own, on a runner that already has R.
# r-lib/actions/setup-r does so when it runs. r-lib/actions/setup-r-dependencies
# cannot wait for the lock of with-r-install-lock.sh, so without a library of
# its own the job would install where the runner's other jobs do (gha#1424).
# It installs pak into R_LIB_FOR_PAK, which it otherwise sets to the shared site
# library, so that names the job's library too (gha#3110).
#
# R reads one user environment file when it starts, and what that file says wins
# over the environment. A self-hosted runner's ~/.Renviron often names the
# shared library, so the job gets a copy of the file that names its own. R skips
# an empty value there, so R_LIBS is set to the library too, not cleared.
#
# Usage: use-job-r-library.sh [PROJECT_PATH]
# Reads RUNNER_TEMP, and writes R_LIBS, R_LIBS_USER, R_LIB_FOR_PAK, and
# R_ENVIRON_USER to GITHUB_ENV.
set -euo pipefail

project="${1:-.}"
library="$RUNNER_TEMP/Library"
environ="$RUNNER_TEMP/job.Renviron"
mkdir -p "$library"

# Read the file before writing the copy: after a first run in this job, the copy
# is the file that R_ENVIRON_USER names.
settings=""
for file in "${R_ENVIRON_USER:-}" "$project/.Renviron" "$HOME/.Renviron"; do
  if [ -f "$file" ]; then
    settings="$(cat -- "$file")"
    break
  fi
done
# The settings can hold tokens, so only this user may read the copy.
umask 077
printf '%s\nR_LIBS=%s\nR_LIBS_USER=%s\nR_LIB_FOR_PAK=%s\n' "$settings" "$library" "$library" "$library" >"$environ"
printf '%s\n' "R_LIBS=$library" "R_LIBS_USER=$library" "R_LIB_FOR_PAK=$library" "R_ENVIRON_USER=$environ" >>"$GITHUB_ENV"
