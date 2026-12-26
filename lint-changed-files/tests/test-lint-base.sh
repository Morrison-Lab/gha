#!/usr/bin/env bash
# Run both changed-code linters the way a person does before a push: LINT_BASE
# set, no pull request, no token, and no GITHUB_ACTION_PATH. Needs lintr.
set -euo pipefail

gha="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
repo="$(mktemp -d)"
trap 'rm -rf "$repo"' EXIT
unset GITHUB_ACTION_PATH GITHUB_REPOSITORY PR_NUMBER
export LINT_BASE=main LINT_FAIL=true

# The fixture has a lint in untouched.R that the branch never edits.
bash "$gha/lint-changed-files/tests/make-fixture.sh" "$repo" --clean
mkdir "$repo/sub"
printf 'old = 1\n' > "$repo/untouched.R"
git_in_repo() {
  git -C "$repo" -c user.name=t -c user.email=t@example.com -c commit.gpgsign=false "$@" # phi-allow
}
git_in_repo init -q -b main
git_in_repo add -A
git_in_repo commit -qm base
git_in_repo checkout -qb work

# expect <pass|fail> <folder> <text the output must hold> <script>
expect() {
  local want="$1" folder="$2" text="$3" script="$4" got=pass out
  out="$(cd "$repo/$folder" && Rscript "$gha/$script/$script.R" 2>&1)" || got=fail
  if [[ "$got" != "$want" || "$out" != *"$text"* ]]; then
    printf '::error::%s: wanted %s with "%s", got %s:\n%s\n' "$script" "$want" "$text" "$got" "$out"
    exit 1
  fi
}

for script in lint-changed-files lint-changed-lines; do
  printf 'fine <- 1\n' > "$repo/new.R"
  git_in_repo add -A
  expect pass . 'No lints on changed' "$script"
  printf 'bad = 1\n' > "$repo/new.R"
  expect fail . 'new.R' "$script"
  expect fail sub 'from the repository root' "$script"
done
echo "Both linters read LINT_BASE."
