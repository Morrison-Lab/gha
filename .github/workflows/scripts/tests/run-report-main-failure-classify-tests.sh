#!/usr/bin/env bash
# Table test for the "Classify the failure" step of report-main-failure.yml.
#
# It runs the step's own `run:` script, not a copy: the script is read out of
# the workflow with Python, and a stub `gh` on PATH stands in for the API. The
# stub hands each page of canned jobs JSON to the real `jq` with the filter the
# script passes through `--jq`, once per page, as `gh api --paginate --jq` does.
# That is what pins the page-reduction bug the review of gha#1774 found: a
# verdict taken from the last page alone fails the two-page cases below.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
workflow="$here/../../report-main-failure.yml"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

python3 - "$workflow" "$work/classify.sh" <<'PY'
import sys
import yaml

wf = yaml.safe_load(open(sys.argv[1]))
steps = wf["jobs"]["report"]["steps"]
run = next(s["run"] for s in steps if s.get("id") == "classify")
open(sys.argv[2], "w").write(run)
PY

mkdir "$work/bin"
cat > "$work/bin/gh" <<'STUB'
#!/usr/bin/env bash
# Stub for `gh api <path> --paginate --jq <filter>`: run the filter on each page.
# `gh api <...>/jobs/<id>/logs` prints the case's log for that job, and fails
# when the case has none.
case "$2" in
  */logs) id="${2%/logs}"; cat "$LOGS_DIR/${id##*/}.txt"; exit ;;
esac
filter=""
while [ $# -gt 0 ]; do
  if [ "$1" = "--jq" ]; then filter="$2"; shift; fi
  shift
done
for page in "$PAGES_DIR"/*.json; do
  jq -r "$filter" "$page"
done
STUB
chmod +x "$work/bin/gh"

failures=0

# run_case NAME EXPECTED PAGE_JSON...
run_case() {
  local name="$1" expected="$2"
  shift 2
  local dir="$work/case-$name"
  mkdir -p "$dir"
  local i=0
  for page in "$@"; do
    i=$((i + 1))
    printf '%s' "$page" > "$dir/$(printf '%02d' "$i").json"
  done
  : > "$work/out"
  PAGES_DIR="$dir" LOGS_DIR="$work/logs" PATH="$work/bin:$PATH" GH_TOKEN=x GH_REPO=o/r RUN_ID=1 \
    GITHUB_OUTPUT="$work/out" bash "$work/classify.sh" > /dev/null 2>&1
  local got
  got="$(sed -n 's/^infra=//p' "$work/out")"
  if [ "$got" = "$expected" ]; then
    echo "ok   $name -> $got"
  else
    echo "FAIL $name: expected infra=$expected, got '$got'"
    failures=$((failures + 1))
  fi
}

checkout_cancelled='{"jobs":[{"conclusion":"failure","steps":[{"name":"Set up job","conclusion":"success"},{"name":"Run actions/checkout@v4","conclusion":"cancelled"}]}]}'
checkout_failed='{"jobs":[{"conclusion":"failure","steps":[{"name":"Run actions/checkout@v4","conclusion":"failure"}]}]}'
setup_failed='{"jobs":[{"conclusion":"failure","steps":[{"name":"Set up job","conclusion":"failure"}]}]}'
test_failed='{"jobs":[{"conclusion":"failure","steps":[{"name":"Run tests","conclusion":"failure"}]}]}'
runner_lost='{"jobs":[{"conclusion":"failure","steps":[]}]}'
timed_out='{"jobs":[{"conclusion":"timed_out","steps":[{"name":"Run actions/checkout@v4","conclusion":"cancelled"}]}]}'
green_only='{"jobs":[{"conclusion":"success","steps":[]}]}'
mixed='{"jobs":[{"conclusion":"failure","steps":[{"name":"Run actions/checkout@v4","conclusion":"failure"}]},{"conclusion":"failure","steps":[{"name":"Run tests","conclusion":"failure"}]}]}'

# Job 11's cluster job never ran. Job 12 failed for a real reason, and its log
# shows the message only as part of the step's script. Job 13 has no log.
# In job 14 Pandoc crashed, and in job 15 it reported an error in the page.
mkdir "$work/logs"
message='not running the steps on the runner (the cluster job did not run normally): banned'
printf '%s\n' "2026-12-27T20:52:25Z ##[error]$message" > "$work/logs/11.txt"
printf '%s\n' "2026-12-27T20:52:25Z echo \"::error::$message\"" "##[error]1 test failed" \
  > "$work/logs/12.txt"
printf '%s\n' $'2027-01-01T06:37:24Z \e[91mERROR: Pandoc conversion failed (exit code 139)\e[39m' \
  "##[error]Process completed with exit code 1." > "$work/logs/14.txt"
printf '%s\n' "2027-01-01T06:37:24Z ERROR: Pandoc conversion failed (exit code 64)" \
  "##[error]Process completed with exit code 1." > "$work/logs/15.txt"
failed_in() { printf '{"jobs":[{"id":%s,"conclusion":"failure","steps":[{"name":"%s","conclusion":"failure"}]}]}' "$1" "$2"; }
cluster_lost="$(failed_in 11 "Run steps")"
cluster_real="$(failed_in 12 "Run steps")"
no_log="$(failed_in 13 "Run steps")"
pandoc_crashed="$(failed_in 14 "Render Quarto project")"
pandoc_error="$(failed_in 15 "Render Quarto project")"

run_case checkout-cancelled true "$checkout_cancelled"
run_case checkout-failed true "$checkout_failed"
run_case setup-failed true "$setup_failed"
run_case real-test-failure false "$test_failed"
run_case runner-lost true "$runner_lost"
run_case timed-out true "$timed_out"
run_case no-failed-job false "$green_only"
run_case mixed-jobs false "$mixed"
# A real failure on page 1 must not be outvoted by an infra failure on page 2.
run_case real-then-infra-pages false "$test_failed" "$checkout_failed"
run_case infra-then-real-pages false "$checkout_failed" "$test_failed"
run_case infra-on-both-pages true "$checkout_failed" "$runner_lost"
run_case cluster-job-lost true "$cluster_lost"
run_case message-only-in-script false "$cluster_real"
run_case log-unreadable false "$no_log"
run_case cluster-lost-and-checkout true "$cluster_lost" "$checkout_failed"
run_case cluster-lost-then-real false "$cluster_lost" "$cluster_real"
run_case real-then-cluster-lost false "$cluster_real" "$cluster_lost"
run_case pandoc-crashed true "$pandoc_crashed"
run_case pandoc-error false "$pandoc_error"
run_case pandoc-crashed-then-real false "$pandoc_crashed" "$test_failed"

if [ "$failures" -ne 0 ]; then
  echo "$failures case(s) failed."
  exit 1
fi
echo "All report-main-failure classifier cases passed."
