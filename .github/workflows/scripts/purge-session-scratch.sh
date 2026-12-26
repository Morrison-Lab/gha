#!/usr/bin/env bash
# Purges temporary scratch files, untracked setup artifacts, and leftover
# repositories prior to auto-commit sweeps (gha#981, gha#983, gha#2618).
# Usage: bash purge-session-scratch.sh [directory]

set -euo pipefail

scripts=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
target_dir="${1:-.}"
cd "$target_dir"

# Find .tmp_* paths without failing under pipefail if find encounters an unreadable directory.
# Uses process substitution to avoid running the loop in a subshell and safely handles null-delimited paths.
while LC_ALL=C IFS= read -r -d '' p; do
  git checkout HEAD -- "$p" 2>/dev/null || rm -rf "$p" 2>/dev/null || true
done < <(find . -name '.tmp_*' -not -path '*/.git/*' -print0 2>/dev/null || true)

for artifact in .github/pkg.lock .github/r-depends.rds; do
  git checkout HEAD -- "$artifact" 2>/dev/null || rm -rf "$artifact" 2>/dev/null || true
done

# A submodule that a branch switch dropped stays on disk as an untracked
# repository, which the sweep's `git add -A` would commit as a broken gitlink.
if root=$(git rev-parse --show-toplevel 2>/dev/null); then
  while LC_ALL=C IFS= read -r -d '' repo; do
    echo "Removing the leftover repository '$repo', which .gitmodules does not name."
    rm -rf "${root:?}/$repo"
  done < <(bash "$scripts/list-stray-repositories.sh")
fi
