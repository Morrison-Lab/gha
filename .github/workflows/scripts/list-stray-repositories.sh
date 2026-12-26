#!/usr/bin/env bash
# List each untracked repository inside the current checkout that .gitmodules
# does not name, NUL-separated and relative to the checkout's root (gha#2618).
#
# `git add -A` stages such a repository as a gitlink with no .gitmodules entry,
# and fails outright when the repository has no commit. They are left behind
# when a branch switch drops a submodule. A submodule that .gitmodules names
# is not listed, so one added on purpose is still committed.
#
# When .gitmodules cannot be read (a merge conflict, say), nothing is listed.
set -euo pipefail

root=$(git rev-parse --show-toplevel)
declared=()
if [ -f "$root/.gitmodules" ]; then
  settings=$(mktemp)
  trap 'rm -f "$settings"' EXIT
  # Exit 1 means the file names no path, and anything else that it is broken.
  rc=0
  git config -z -f "$root/.gitmodules" --get-regexp '^submodule\..*\.path$' > "$settings" || rc=$?
  if [ "$rc" -gt 1 ]; then
    echo "list-stray-repositories: could not read .gitmodules, so no repository is treated as stray." >&2
    exit 0
  fi
  # Each record is the key, a newline, and the path.
  while LC_ALL=C IFS= read -r -d '' record; do
    path=${record#*$'\n'}
    declared+=("${path%/}")
  done < "$settings"
fi

while LC_ALL=C IFS= read -r -d '' path; do
  # Git ends the name with a slash only for a nested repository.
  [[ "$path" == */ ]] || continue
  path=${path%/}
  for known in ${declared[@]+"${declared[@]}"}; do
    [ "$path" != "$known" ] || continue 2
  done
  printf '%s\0' "$path"
done < <(git -C "$root" ls-files --others --exclude-standard -z)
