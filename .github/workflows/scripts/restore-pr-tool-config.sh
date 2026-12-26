#!/usr/bin/env bash
# Puts back the pull request's own copies of files that claude-code-action took
# from a trusted branch, so that an automatic commit doesn't push the reset onto
# the PR (gha#2068). Run it from the root of the checkout, after the session.
# Usage: restore-pr-tool-config.sh <branch>...
#   The branches on origin that the action may have taken the files from.
#
# Run it only for a PR whose author lacks write access (every bot counts as one).
# The action replaces these files on no other PR, and there a difference is the
# agent's own work. On such a PR it replaces .npmrc, bunfig.toml, tracked
# node_modules files, the commands in package.json, and files that claude_args
# names (restrict_untrusted_prs, on by default in v1.0.298), and it denies Claude
# edits to them. It never touches the index, so a path with a staged change was
# changed by the session and is left alone.

set -euo pipefail

git rev-parse --verify --quiet HEAD >/dev/null || exit 0

# Whether a tracked file differs from HEAD in the working tree only.
only_on_disk() {
  ! git diff --quiet -- ":(top,literal)$1" &&
    git diff --cached --quiet HEAD -- ":(top,literal)$1"
}

put_back() {
  if only_on_disk "$1"; then
    echo "Putting back the pull request's own '$1'."
    git checkout -q HEAD -- ":(top,literal)$1"
  fi
}

# Whether one of the branches has exactly what is on disk at a path. The action
# writes a file's stored bytes, and a link as a link.
from_a_branch() {
  local path=$1 oid branch
  shift
  if [ -L "$path" ]; then
    oid=$(printf '%s' "$(readlink -- "$path")" | git hash-object --stdin)
  else
    oid=$(git hash-object --no-filters -- "$path")
  fi
  [ -n "$oid" ] || return 1
  for branch in "$@"; do
    if [ "$(git rev-parse --verify --quiet "refs/remotes/origin/$branch:$path" || true)" = "$oid" ]; then
      return 0
    fi
  done
  return 1
}

names=(":(top).npmrc" ":(top)bunfig.toml" ":(top)node_modules")

# Files that only the trusted branch has. The PR lacks them, so they are untracked.
# A path that ends in "/" is a repository of its own, which the action never makes.
while LC_ALL=C IFS= read -r -d '' path; do
  if [[ "$path" != */ ]] && from_a_branch "$path" "$@"; then
    echo "Removing '$path', which the pull request does not have."
    rm -f -- "$path"
  fi
done < <(git ls-files --others --exclude-standard -z -- "${names[@]}")

while LC_ALL=C IFS= read -r -d '' path; do
  put_back "$path"
done < <(git diff --name-only -z -- "${names[@]}")

# The action keeps the PR's version of the other files that it replaces in
# .claude-pr/. A repository that tracks that directory itself is left alone.
if [ -d .claude-pr ] && [ -z "$(git ls-files -- .claude-pr | head -n 1)" ]; then
  while LC_ALL=C IFS= read -r -d '' copy; do
    put_back "${copy#.claude-pr/}"
  done < <(find .claude-pr -type f -print0)
fi

# Except a package.json that is a link.
while IFS= read -r -d '' path; do
  if [[ $(git ls-files --stage -- ":(top,literal)$path") == 120000* ]]; then
    put_back "$path"
  fi
done < <(git diff --name-only -z -- ":(top,glob)**/package.json")
