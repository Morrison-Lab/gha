#!/usr/bin/env bash
# Offline tests for opencode-code-review's "Capture diff and changed-file
# list" step (gha#2563) and the prompt that names the diff (gha#2673):
# extract each step's `run:` block and run it against a
# stub `gh`, asserting that the diff and the changed-file list land inside
# GITHUB_WORKSPACE. opencode auto-rejects reads outside its project
# directory, so a diff written to /tmp could not be paged on a long PR and
# the review exited 0 with nothing to say.
#
# Extracted by line scan, as run-opencode-run-step-tests.sh does, because the
# self-test job installs only bash/jq.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
workflow="$here/../../opencode-code-review.yml"

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

extract_step() {
  awk -v header="      - name: $1" '
  $0 == header { in_step = 1 }
  in_step && /^        run: \|/ { in_body = 1; next }
  in_body && /^          / { sub(/^          /, ""); print; next }
  in_body && /^$/ { print; next }
  in_body { exit }
' "$workflow" > "$2"
  if [[ ! -s "$2" ]]; then
    echo "FAIL: could not extract the '$1' run block" >&2
    exit 1
  fi
  bash -n "$2" || { echo "FAIL: the '$1' script does not parse" >&2; exit 1; }
}
extract_step 'Capture diff and changed-file list' "$tmp/step.sh"
extract_step 'Compose prompt file' "$tmp/prompt-step.sh"

# Stub gh: `pr diff --patch` prints DIFF_LINES numbered lines,
# `pr diff --name-only` prints two paths, and a plain `pr diff` prints a net
# diff of NET_CONTEXT context lines between one moved line's two sides, then
# NET_ADDED added lines, or fails when NET_ADDED is unset.
mkdir "$tmp/bin"
cat > "$tmp/bin/gh" <<'STUB'
#!/usr/bin/env bash
case " $* " in
  *" --name-only "*) printf 'a.qmd\nb.qmd\n' ;;
  *" --patch "*) seq 1 "$DIFF_LINES" | sed 's/^/+line /' ;;
  " pr diff 1 --repo o/r ")
    [[ -n "${NET_ADDED:-}" ]] || { echo "net diff refused" >&2; exit 1; }
    printf 'diff --git a/a.qmd b/a.qmd\n--- a/a.qmd\n+++ b/a.qmd\n@@ -1 +1 @@\n-moved line\n'
    seq 1 "$NET_CONTEXT" | sed 's/^/ context /'
    echo '+moved line'
    seq 1 "$NET_ADDED" | sed 's/^/+line /' ;;
  *) echo "unexpected gh call: $*" >&2; exit 64 ;;
esac
STUB
chmod +x "$tmp/bin/gh"

run_case() {
  local name="$1" lines="$2" max="$3" ws="$tmp/ws-${4:-$1}"
  mkdir -p "$ws"
  (
    export PATH="$tmp/bin:$PATH" GITHUB_WORKSPACE="$ws" GITHUB_OUTPUT="$tmp/gho-$name.txt" \
      GH_TOKEN=x REPO=o/r PR_NUMBER=1 MAX_DIFF_BYTES="$max" DIFF_LINES="$lines"
    cd "$ws"
    bash "$tmp/step.sh"
  ) > "$tmp/out-$name.txt" 2>&1 || {
    echo "FAIL [$name]: the step exited non-zero" >&2
    sed 's/^/    /' "$tmp/out-$name.txt" >&2
    exit 1
  }
}

check_case() {
  local name="$1" want_trunc="$2" ws="$tmp/ws-${3:-$1}" diff names trunc
  diff=$(sed -n 's/^diff-file=//p' "$tmp/gho-$name.txt")
  names=$(sed -n 's/^names-file=//p' "$tmp/gho-$name.txt")
  trunc=$(sed -n 's/^diff-truncated=//p' "$tmp/gho-$name.txt")
  for f in "$diff" "$names"; do
    case "$f" in
      "$ws"/*) ;;
      *) echo "FAIL [$name]: '$f' is outside GITHUB_WORKSPACE '$ws'" >&2; exit 1 ;;
    esac
    [[ -s "$f" ]] || { echo "FAIL [$name]: '$f' is missing or empty" >&2; exit 1; }
  done
  [[ "$trunc" == "$want_trunc" ]] || { echo "FAIL [$name]: diff-truncated=$trunc, want $want_trunc" >&2; exit 1; }
  grep -qx 'b.qmd' "$names" || { echo "FAIL [$name]: changed-file list lacks b.qmd" >&2; exit 1; }
  echo "pass [$name] diff-truncated=$trunc"
}

# A long diff, the gha#2563 case: more lines than one opencode read returns.
run_case long 5000 400000
check_case long 0

# Over MAX_DIFF_BYTES with no readable net diff: the per-commit patches stay
# and are truncated in place, still inside the workspace.
run_case truncated 5000 2000
check_case truncated 1
grep -q 'diff truncated at 2000 bytes' "$(sed -n 's/^diff-file=//p' "$tmp/gho-truncated.txt")" \
  || { echo "FAIL [truncated]: no truncation note in the diff file" >&2; exit 1; }

grep -q '::warning::Could not read the net diff' "$tmp/out-truncated.txt" \
  || { echo "FAIL [truncated]: no warning about the net diff" >&2; exit 1; }
grep -qx '+line 1' "$tmp/ws-truncated/.opencode-review-input/pr.diff" \
  || { echo "FAIL [truncated]: the per-commit patches were not kept" >&2; exit 1; }

# gha#2558: over the cap, the net diff replaces the per-commit patches, then
# each run of context lines becomes one `~`, and the diff is cut only when that
# is not enough.
check_trim() {
  local name="$1" want="$2" context="$3" added="$4" diff got
  diff="$tmp/ws-$name/.opencode-review-input/pr.diff"
  got=$(sed -n 's/^diff-trimmed=//p' "$tmp/gho-$name.txt")
  [[ "$got" == "$want" ]] || { echo "FAIL [$name]: diff-trimmed=$got, want $want" >&2; exit 1; }
  got=$(grep -c '^ context ' "$diff" || true)
  [[ "$got" == "$context" ]] || { echo "FAIL [$name]: $got context lines, want $context" >&2; exit 1; }
  got=$(grep -c '^+line ' "$diff" || true)
  [[ "$got" == "$added" ]] || { echo "FAIL [$name]: $got changed lines, want $added" >&2; exit 1; }
}
NET_ADDED=20 NET_CONTEXT=20 run_case net 5000 2000
check_case net 0
check_trim net 0 20 20
NET_ADDED=20 NET_CONTEXT=5000 run_case trimmed 5000 2000
check_case trimmed 0
check_trim trimmed 1 0 20
# The `~` between the two sides is what shows the line moved.
[[ "$(sed -n '2,7p' "$tmp/ws-trimmed/.opencode-review-input/pr.diff")" == \
   $'--- a/a.qmd\n+++ b/a.qmd\n@@ -1 +1 @@\n-moved line\n~\n+moved line' ]] \
  || { echo "FAIL [trimmed]: the headers, the removed line, or the gap mark is gone" >&2; exit 1; }
NET_ADDED=5000 NET_CONTEXT=20 run_case still-long 5000 2000
check_case still-long 1

# A second run in the same workspace (a re-run on a reused self-hosted
# checkout) replaces the old input rather than failing on the existing dir.
run_case rerun 10 400000 long
check_case rerun 0 long
[[ "$(wc -l < "$tmp/ws-long/.opencode-review-input/pr.diff")" -eq 10 ]] \
  || { echo "FAIL [rerun]: the old diff was not replaced" >&2; exit 1; }

# gha#2673: the prompt names the diff file by its path in the workspace, so
# the agent does not go looking for it elsewhere.
GITHUB_WORKSPACE="$tmp/ws-long" GITHUB_OUTPUT="$tmp/gho-prompt.txt" \
  DIFF_FILE="$tmp/ws-long/.opencode-review-input/pr.diff" \
  NAMES_FILE="$tmp/ws-long/.opencode-review-input/changed-files.txt" \
  REPO=o/r PR_NUMBER=1 DIFF_TRUNCATED=0 DIFF_TRIMMED=1 PROMPT_ADDENDUM='' \
  EVENT_HEAD_SHA=0123456789abcdef0123456789abcdef01234567 \
  bash "$tmp/prompt-step.sh"
prompt=$(sed -n 's/^prompt-file=//p' "$tmp/gho-prompt.txt")
grep -q '^\.opencode-review-input/pr\.diff in the working directory' "$prompt" \
  || { echo "FAIL [prompt]: the prompt does not name the diff file" >&2; exit 1; }
grep -q 'context lines was replaced by one line holding a tilde' "$prompt" \
  || { echo "FAIL [prompt]: the prompt does not say the context is gone" >&2; exit 1; }
rm -f "$prompt"
echo "pass [prompt]"

echo "All opencode prep-diff scenarios passed."
