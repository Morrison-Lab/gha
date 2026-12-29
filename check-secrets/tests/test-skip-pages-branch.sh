#!/usr/bin/env bash
#
# Run the REAL gitleaks through scan-secrets.sh with the `log-opts` value that
# skips the published pages (gha#3159), and prove what that value leaves out:
# `gh-pages`, and nothing else.
#
# git reads `--exclude` only for the `--all` that follows it, and it matches a
# full ref name, so a small slip either scans everything again (slow, and
# silent) or skips a source branch (a missed credential, and silent too).
#
# The `secrets` selftest job passes the value it scans with, so the value
# tested here is the one in use.
#
# Run with:
#   GITLEAKS_BIN_DIR=<dir holding gitleaks> SKIP_PAGES_LOG_OPTS='<value>' \
#     bash check-secrets/tests/test-skip-pages-branch.sh
set -euo pipefail

: "${GITLEAKS_BIN_DIR:?GITLEAKS_BIN_DIR must name the directory that holds gitleaks}"
: "${SKIP_PAGES_LOG_OPTS:?SKIP_PAGES_LOG_OPTS must hold the log-opts value to test}"

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
scan_script="$script_dir/../scan-secrets.sh"
work_dir="$(mktemp -d)"
trap 'rm -rf "$work_dir"' EXIT
origin="$work_dir/origin"
clone="$work_dir/clone"
failures=0

# The `secrets` job scans this file too, so the credential is put together from
# halves at run time.
credential_line="api_""key: zq81Lk02Xv77""Pw93Rt55"

git_fixture() {
  git -C "$origin" -c user.name=t -c user.email=t@example.invalid "$@" # phi-allow (throwaway fixture identity, not PHI)
}

# Commit a credential in the file $2 on a new branch $1 that starts at main.
# $3 says whether a later commit removes it again.
branch_with_credential() {
  git_fixture checkout -q -b "$1" main
  printf '%s\n' "$credential_line" > "$origin/$2"
  git_fixture add -A
  git_fixture commit -qm "add $2"
  if [ "${3:-kept}" = "removed" ]; then
    git_fixture rm -q "$2"
    git_fixture commit -qm "remove $2"
  fi
}

mkdir "$origin"
git -C "$origin" init -q -b main
echo text > "$origin/readme.md"
git_fixture add -A
git_fixture commit -qm start
branch_with_credential gh-pages pages.yml
branch_with_credential feature feature.yml
branch_with_credential old removed.yml removed
branch_with_credential claude/gh-pages lookalike.yml
branch_with_credential pull-merge merge.yml
branch_with_credential released tag.yml
git_fixture tag v1
git_fixture checkout -q main
git_fixture branch -q -D released

# What actions/checkout leaves with `fetch-depth: 0` on a pull request: every
# branch under refs/remotes/origin, every tag, and the merge commit under
# refs/remotes/pull. The commit tagged v1 is on no branch.
git clone -q "$origin" "$clone"
git -C "$clone" update-ref refs/remotes/pull/1/merge refs/remotes/origin/pull-merge
git -C "$clone" update-ref -d refs/remotes/origin/pull-merge
git -C "$clone" checkout -q --detach refs/remotes/pull/1/merge

printf '[extend]\nuseDefault = true\n' > "$work_dir/config.toml"

# $1 names the case, $2 is the log-opts value, and $3 is the files whose
# credential must be found, in order.
check_found() {
  local name="$1" log_opts="$2" expected="$3" actual
  echo "test: $name"
  rm -f "$work_dir/report.json"
  if ! env SECRETS_TARGET="$clone" SECRETS_GENERATED_CONFIG="$work_dir/config.toml" \
    SECRETS_REPORT_PATH="$work_dir/report.json" SECRETS_LOG_OPTS="$log_opts" SECRETS_FAIL=false \
    GITHUB_STEP_SUMMARY=/dev/null bash "$scan_script" > "$work_dir/log.txt" 2>&1; then
    echo "  FAIL [$name]: the scan did not run" >&2
    # Without its annotations, which would mark this job's own run.
    grep -v '^::' "$work_dir/log.txt" >&2 || true
    failures=$((failures + 1))
    return
  fi
  actual="$(jq -r '[.[].File] | unique | join(" ")' "$work_dir/report.json")"
  if [ "$actual" != "$expected" ]; then
    echo "  FAIL [$name]: expected findings in '$expected', got '$actual'" >&2
    failures=$((failures + 1))
  fi
}

check_found "an empty value scans every branch, the published pages included" "" \
  "feature.yml lookalike.yml merge.yml pages.yml removed.yml tag.yml"
check_found "the value skips gh-pages and nothing else" "$SKIP_PAGES_LOG_OPTS" \
  "feature.yml lookalike.yml merge.yml removed.yml tag.yml"

if [ "$failures" -ne 0 ]; then
  echo "$failures case(s) failed." >&2
  exit 1
fi
echo "All skip-pages-branch tests passed."
