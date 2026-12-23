#!/usr/bin/env bash
#
# Run the REAL gitleaks under the config build-gitleaks-config.sh writes.
#
# test-build-config.sh reads the generated TOML as text, so it can say that a
# line is there but not what gitleaks makes of it. Two mistakes get past it: a
# TOML slip that gitleaks refuses to load, and an allowlist that loads but
# suppresses more than it says. The second is silent -- `paths` beside
# `regexes` means OR unless the table says otherwise, which would hide every
# credential in a workflow file (gha#2116).
#
# Needs gitleaks, so it runs in the `secrets` selftest job, which has just
# installed it, rather than in the offline `secrets-tests` job.
#
# Run with:
#   GITLEAKS_BIN_DIR=<dir holding gitleaks> bash check-secrets/tests/test-generated-config.sh
set -euo pipefail

: "${GITLEAKS_BIN_DIR:?GITLEAKS_BIN_DIR must name the directory that holds gitleaks}"
gitleaks="$GITLEAKS_BIN_DIR/gitleaks"
[ -x "$gitleaks" ] || { echo "no gitleaks at $gitleaks" >&2; exit 1; }

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
build_script="$script_dir/../build-gitleaks-config.sh"
work_dir="$(mktemp -d)"
trap 'rm -rf "$work_dir"' EXIT
repo="$work_dir/repo"
failures=0

# The `secrets` job scans this file too, so no line of it may look like a
# credential: each fixture line is put together from halves at run time.
citation_line="exclude-""keys: abramson2021""algebra"
credential_line="api_""key: zq81Lk02Xv77""Pw93Rt55"

mkdir -p "$repo/.github/workflows" "$repo/.github/actions/a" "$repo/config" "$repo/docs"
printf '      %s\n      %s\n' "$citation_line" "$credential_line" > "$repo/.github/workflows/w.yml"
printf '      bib-%s\n' "$citation_line" > "$repo/.github/actions/a/action.yml"
printf '%s\n' "$citation_line" > "$repo/config/c.yml"
printf '%s\n' "$credential_line" > "$repo/docs/d.yml"
git -C "$repo" init -q
git -C "$repo" add -A
git -C "$repo" -c user.name=t -c user.email=t@example.invalid commit -qm fixture # phi-allow (throwaway fixture identity, not PHI)

# $1 names the case, $2 is the expected findings as `file:line` in order, and
# the rest are SECRETS_* settings for the generator.
check_findings() {
  local name="$1" expected="$2" actual
  shift 2
  echo "test: $name"
  env SECRETS_TARGET="$repo" SECRETS_GENERATED_CONFIG="$work_dir/config.toml" "$@" \
    bash "$build_script" > /dev/null
  rm -f "$work_dir/report.json"
  if ! "$gitleaks" git "$repo" --config "$work_dir/config.toml" --redact --no-banner \
    --exit-code 0 --report-path "$work_dir/report.json" > "$work_dir/log.txt" 2>&1; then
    echo "  FAIL [$name]: gitleaks could not run under the generated config" >&2
    cat "$work_dir/log.txt" >&2
    failures=$((failures + 1))
    return
  fi
  actual="$(jq -r '[.[] | "\(.File):\(.StartLine)"] | sort | join(" ")' "$work_dir/report.json")"
  if [ "$actual" != "$expected" ]; then
    echo "  FAIL [$name]: expected findings '$expected', got '$actual'" >&2
    failures=$((failures + 1))
  fi
}

check_findings "a citation-key list is passed over in workflow and action files only" \
  ".github/workflows/w.yml:2 config/c.yml:1 docs/d.yml:1"

check_findings "paths-ignore adds its own paths and changes nothing else" \
  ".github/workflows/w.yml:2 config/c.yml:1" \
  SECRETS_PATHS_IGNORE='^docs/'

printf 'abramson2021[a-z]+\n' > "$work_dir/allow.txt"
check_findings "allowlist-file adds its own regexes and changes nothing else" \
  ".github/workflows/w.yml:2 docs/d.yml:1" \
  SECRETS_ALLOWLIST_FILE="$work_dir/allow.txt"

printf '[extend]\nuseDefault = true\n' > "$work_dir/custom.toml"
check_findings "a caller's own config keeps the citation-key allowlist" \
  ".github/workflows/w.yml:2 config/c.yml:1 docs/d.yml:1" \
  SECRETS_CONFIG="$work_dir/custom.toml"

if [ "$failures" -ne 0 ]; then
  echo "$failures case(s) failed." >&2
  exit 1
fi
echo "All generated-config tests passed."
