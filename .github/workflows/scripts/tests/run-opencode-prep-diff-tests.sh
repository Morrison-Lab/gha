#!/usr/bin/env bash
# Offline tests for opencode-code-review's "Capture diff and changed-file
# list" step (gha#2563): extract the step's `run:` block and run it against a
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

awk '
  /^      - name: Capture diff and changed-file list$/ { in_step = 1 }
  in_step && /^        run: \|/ { in_body = 1; next }
  in_body && /^          / { sub(/^          /, ""); print; next }
  in_body && /^$/ { print; next }
  in_body { exit }
' "$workflow" > "$tmp/step.sh"
if [[ ! -s "$tmp/step.sh" ]]; then
  echo "FAIL: could not extract the Capture diff run block" >&2
  exit 1
fi
bash -n "$tmp/step.sh" || { echo "FAIL: extracted script does not parse" >&2; exit 1; }

# Stub gh: `pr diff --patch` prints DIFF_LINES numbered lines, and
# `pr diff --name-only` prints two paths.
mkdir "$tmp/bin"
cat > "$tmp/bin/gh" <<'STUB'
#!/usr/bin/env bash
case " $* " in
  *" --name-only "*) printf 'a.qmd\nb.qmd\n' ;;
  *" --patch "*) seq 1 "$DIFF_LINES" | sed 's/^/+line /' ;;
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

# Over MAX_DIFF_BYTES: truncated in place, still inside the workspace.
run_case truncated 5000 2000
check_case truncated 1
grep -q 'diff truncated at 2000 bytes' "$(sed -n 's/^diff-file=//p' "$tmp/gho-truncated.txt")" \
  || { echo "FAIL [truncated]: no truncation note in the diff file" >&2; exit 1; }

# A second run in the same workspace (a re-run on a reused self-hosted
# checkout) replaces the old input rather than failing on the existing dir.
run_case rerun 10 400000 long
check_case rerun 0 long
[[ "$(wc -l < "$tmp/ws-long/.opencode-review-input/pr.diff")" -eq 10 ]] \
  || { echo "FAIL [rerun]: the old diff was not replaced" >&2; exit 1; }

echo "All opencode prep-diff scenarios passed."
