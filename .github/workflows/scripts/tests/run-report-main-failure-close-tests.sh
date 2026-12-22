#!/usr/bin/env bash
# Table test for the "Close the failure issue" step of report-main-failure.yml
# (gha#1776).
#
# It runs the step's own `run:` script, read out of the workflow with Python,
# against a stub `gh`. The stub runs the script's `--jq` filter on each page of
# canned issues, as `gh api --paginate --jq` does, and logs every
# `gh issue comment` and `gh issue close` call, so each case asserts exactly
# which issues were closed.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
workflow="$here/../../report-main-failure.yml"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

python3 - "$workflow" "$work/close.sh" <<'PY'
import sys
import yaml

wf = yaml.safe_load(open(sys.argv[1]))
steps = wf["jobs"]["close"]["steps"]
run = next(s["run"] for s in steps if s.get("name") == "Close the failure issue")
open(sys.argv[2], "w").write(run)
PY

mkdir "$work/bin"
cat > "$work/bin/gh" <<'STUB'
#!/usr/bin/env bash
# Stub: `gh api PATH ... --jq F` runs F on each page of PATH's canned answer:
# the issue list, one issue (issue-N.json), or its comments (comments-N*.json).
# `gh issue comment|close N` appends "comment N" or "close N" to $CALLS.
if [ "$1" = "api" ]; then
  path="${2%%\?*}"
  filter=""
  while [ $# -gt 0 ]; do
    if [ "$1" = "--jq" ]; then filter="$2"; shift; fi
    shift
  done
  case "$path" in
    */issues) pages=("$PAGES_DIR"/list-*.json) ;;
    */comments) n="${path%/comments}"; pages=("$PAGES_DIR"/comments-"${n##*/}"-*.json) ;;
    */issues/*) pages=("$PAGES_DIR/issue-${path##*/}.json") ;;
    *) exit 1 ;;
  esac
  for page in "${pages[@]}"; do
    [ ! -e "$page" ] || jq -r "$filter" "$page" || exit 1
  done
  [ "$path" != "${STUB_FAIL:-}" ] || exit 1
  exit 0
fi
if [ "$1" = "issue" ]; then
  echo "$2 $3" >> "$CALLS"
  exit 0
fi
exit 1
STUB
chmod +x "$work/bin/gh"

failures=0

issue() { printf '{"number":%s,"title":"%s"}' "$1" "$2"; }
pr() { printf '{"number":%s,"title":"%s","pull_request":{}}' "$1" "$2"; }

bot='github-actions[bot]'
# report LOGIN RUN_ID: an issue or a comment by LOGIN that reports a failed run,
# in the words of the workflow's own "File or update the failure issue" step.
report() {
  jq -n --arg login "$1" --arg url "https://github.com/o/r/actions/runs/$2" '{user: {login: $login},
    body: "`Check links` failed on `main`.\n\n- **Run:** \($url) (attempt 1)\n- **Commit:** `abc`"}'
}

# put CASE FILE JSON: canned answer for a later run_case with the same name.
put() { mkdir -p "$work/case-$1"; printf '%s' "$3" > "$work/case-$1/$2.json"; }

# run_case NAME EXPECTED_CALLS PAGE_JSON...
# EXPECTED_CALLS is the logged calls joined with spaces.
run_case() {
  local name="$1" expected="$2"
  shift 2
  local dir="$work/case-$name"
  mkdir -p "$dir"
  local i=0
  for page in "$@"; do
    i=$((i + 1))
    printf '%s' "$page" > "$dir/list-$(printf '%02d' "$i").json"
  done
  : > "$work/calls"
  PAGES_DIR="$dir" CALLS="$work/calls" PATH="$work/bin:$PATH" GH_TOKEN=x \
    GH_REPO=o/r TITLE="Main CI failing: Check links" RUN_URL=https://example.test/run \
    RUN_ID=1000 HEAD_SHA=abc bash "$work/close.sh" > /dev/null || echo "exit $?" >> "$work/calls"
  local got
  got="$(paste -sd' ' "$work/calls")"
  if [ "$got" = "$expected" ]; then
    echo "ok   $name"
  else
    echo "::error::$name: expected [$expected], got [$got]"
    failures=$((failures + 1))
  fi
}

run_case "the matching issue is commented on and closed" \
  "comment 5 close 5" \
  "[$(issue 5 'Main CI failing: Check links'),$(issue 6 'Something else')]"
run_case "no matching issue closes nothing" \
  "" \
  "[$(issue 6 'Something else')]"
run_case "a title that only starts the same is not a match" \
  "" \
  "[$(issue 7 'Main CI failing: Check links extra')]"
run_case "a pull request with the title is not closed" \
  "" \
  "[$(pr 8 'Main CI failing: Check links')]"
run_case "a match on the second page is found" \
  "comment 9 close 9" \
  "[$(issue 1 'Other')]" "[$(issue 9 'Main CI failing: Check links')]"
run_case "duplicates are all closed" \
  "comment 3 close 3 comment 4 close 4" \
  "[$(issue 3 'Main CI failing: Check links'),$(issue 4 'Main CI failing: Check links')]"

# A success closes the issue only when no newer run has failed (gha#1892).
open5="[$(issue 5 'Main CI failing: Check links')]"

name="the re-run of the failed run closes its issue"
put "$name" issue-5 "$(report "$bot" 1000)"
run_case "$name" "comment 5 close 5" "$open5"

name="an older failure does not hold the issue"
put "$name" issue-5 "$(report "$bot" 998)"
put "$name" comments-5-1 "[$(report "$bot" 999)]"
run_case "$name" "comment 5 close 5" "$open5"

name="a newer failure in a comment keeps the issue open"
put "$name" issue-5 "$(report "$bot" 998)"
put "$name" comments-5-1 "[$(report "$bot" 999)]"
put "$name" comments-5-2 "[$(report "$bot" 1001),$(report "$bot" 997)]"
run_case "$name" "" "$open5"

name="a newer failure in the issue itself keeps it open"
put "$name" issue-5 "$(report "$bot" 1001)"
run_case "$name" "" "$open5"

name="another person's comment does not hold the issue"
put "$name" issue-5 "$(report "$bot" 998)"
put "$name" comments-5-1 "[$(report someone 9999)]"
run_case "$name" "comment 5 close 5" "$open5"

name="only the issue with a newer failure stays open"
put "$name" issue-3 "$(report "$bot" 1001)"
put "$name" issue-4 "$(report "$bot" 998)"
run_case "$name" "comment 4 close 4" \
  "[$(issue 3 'Main CI failing: Check links'),$(issue 4 'Main CI failing: Check links')]"

name="an issue whose comments cannot be read stays open"
put "$name" issue-5 "$(report "$bot" 998)"
STUB_FAIL=repos/o/r/issues/5/comments run_case "$name" "exit 1" "$open5"

name="an issue that cannot be read stays open"
put "$name" comments-5-1 "[$(report "$bot" 998)]"
STUB_FAIL=repos/o/r/issues/5 run_case "$name" "exit 1" "$open5"

# The step reads the line that the report step writes, so the two must agree.
if ! grep -qF -- '- **Run:** ${{ github.event.workflow_run.html_url }}' "$workflow"; then
  echo "::error::the report step no longer writes the '- **Run:** <url>' line that the close step reads"
  failures=$((failures + 1))
fi

if [ "$failures" -gt 0 ]; then
  echo "::error::$failures report-main-failure close case(s) failed"
  exit 1
fi
echo "All report-main-failure close cases passed."
