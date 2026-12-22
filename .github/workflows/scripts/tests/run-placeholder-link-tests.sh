#!/usr/bin/env bash
# Tests for the prior-verdict link rewrite in claude-code-review.yml's
# "Post review comment" step (gha#1766). The step runs in the caller's
# checkout, so the rewrite is inline there; this suite extracts the lines
# between its begin and end markers and runs them against a stub `gh`.
# The stub feeds sample comment JSON through the step's own `--jq` filter,
# so the author and heading match is tested, not only the rewrite.
# It also runs the context step's SUMMARY filter, which gives the reviewer
# the prior verdicts and their links (gha#2283).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
WORKFLOW="$ROOT/.github/workflows/claude-code-review.yml"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# Strip the YAML block indentation from the marked lines.
sed -n '/# placeholder-link rewrite begin/,/# placeholder-link rewrite end/p' "$WORKFLOW" \
  | sed -E 's/^ {10}//' > "$TMP/rewrite.sh"
if ! grep -q 'PLACEHOLDER_RE=' "$TMP/rewrite.sh"; then
  echo "::error::could not extract the rewrite block from $WORKFLOW"
  exit 1
fi

mkdir -p "$TMP/bin"
cat > "$TMP/bin/gh" <<'EOF'
#!/usr/bin/env bash
# Stub: run the caller's --jq filter over the one page in $STUB_JSON,
# as `gh api --jq` does, or fail when asked.
[ "${STUB_FAIL:-}" = 1 ] && exit 1
filter=""
while [ "$#" -gt 0 ]; do
  if [ "$1" = "--jq" ]; then
    filter="$2"
    shift
  fi
  shift
done
if [ -z "$filter" ]; then
  echo "stub gh: no --jq filter given" >&2
  exit 2
fi
printf '%s' "${STUB_JSON:-[]}" | jq -r "$filter"
EOF
chmod +x "$TMP/bin/gh"

fails=0
run_case() {
  local name="$1" review="$2" expect="$3" json="${4:-[]}" stub_fail="${5:-}"
  local got
  # `bash -e`, as the runner runs a `run:` step with no `shell:` key.
  if ! got="$(PATH="$TMP/bin:$PATH" STUB_JSON="$json" STUB_FAIL="$stub_fail" \
    REVIEW="$review" REPO=o/r PR_NUMBER=7 \
    bash -e -c 'source "$1" >/dev/null; printf "%s" "$REVIEW"' _ "$TMP/rewrite.sh")"; then
    echo "::error::$name: the rewrite block exited non-zero"
    fails=$((fails + 1))
    return 0
  fi
  if [ "$got" = "$expect" ]; then
    echo "ok   $name"
  else
    echo "::error::$name: expected [$expect], got [$got]"
    fails=$((fails + 1))
  fi
}

PRIOR=https://github.com/o/r/pull/7#issuecomment-111
NEWER=https://github.com/o/r/pull/7#issuecomment-222
PR_URL=https://github.com/o/r/pull/7

comment() {
  # comment <login> <body-json> <html_url>
  printf '{"user":{"login":"%s"},"body":%s,"html_url":"%s"}' "$1" "$2" "$3"
}

# Two verdicts, plus comments the filter must skip: a human's verdict,
# a bot comment with no heading, and a bot comment whose body is null.
# The null body sits before the newer verdict, so a filter that aborts on
# it never reaches that verdict and the first case fails.
two_verdicts="[$(comment 'github-actions[bot]' '"### Code Review\nok"' "$PRIOR"),\
$(comment 'someone' '"### Verdict\nmine"' https://github.com/o/r/pull/7#issuecomment-150),\
$(comment 'github-actions[bot]' 'null' https://github.com/o/r/pull/7#issuecomment-160),\
$(comment 'claude[bot]' '"### Verdict\nReady"' "$NEWER"),\
$(comment 'github-actions[bot]' '"Cost: $1"' https://github.com/o/r/pull/7#issuecomment-300)]"
no_verdicts="[$(comment 'someone' '"### Verdict\nmine"' https://github.com/o/r/pull/7#issuecomment-150),\
$(comment 'github-actions[bot]' 'null' https://github.com/o/r/pull/7#issuecomment-400)]"

run_case "absolute placeholder becomes the newest prior verdict" \
  "see https://github.com/o/r/pull/7#issuecomment-placeholder, posted" \
  "see $NEWER, posted" "$two_verdicts"
run_case "markdown link target is rewritten, brackets kept" \
  "[prior](https://github.com/o/r/pull/7#issuecomment-placeholder)." \
  "[prior]($NEWER)." "$two_verdicts"
run_case "relative fragment is rewritten" \
  "[prior](#issuecomment-PLACEHOLDER)" "[prior]($NEWER)" "$two_verdicts"
run_case "relative path before the fragment is replaced, not kept" \
  "[prior](pull/7#issuecomment-placeholder)" "[prior]($NEWER)" "$two_verdicts"
run_case "a real numeric comment link is left alone" \
  "see $PRIOR and done" "see $PRIOR and done" "$two_verdicts"
run_case "human verdicts, headless and null-body bot comments are skipped" \
  "see #issuecomment-xyz now" "see $PR_URL now" "$no_verdicts"
run_case "no comments falls back to the PR" \
  "see #issuecomment-xyz now" "see $PR_URL now" "[]"
run_case "an API failure falls back to the PR" \
  "see #issuecomment-xyz now" "see $PR_URL now" "$two_verdicts" 1
run_case "text with no comment link is unchanged" \
  "Ready for merge." "Ready for merge." "$two_verdicts"

# The context step's prior-verdict summary, from the same sample comments.
sed -n '/^ *SUMMARY=\$(gh api/,/|| true)$/p' "$WORKFLOW" > "$TMP/summary.sh"
summary="$(PATH="$TMP/bin:$PATH" STUB_JSON="$two_verdicts" REPO=o/r PR_NUMBER=7 \
  bash -e -c 'source "$1"; printf "%s" "${SUMMARY:?}"' _ "$TMP/summary.sh" \
  | sed -n 's/^=== Summary posted .* at \(.*\) ===$/\1/p')" || true
if [ "$summary" = "$PRIOR"$'\n'"$NEWER" ]; then
  echo "ok   the summary keeps the verdicts after a null-body comment"
else
  echo "::error::summary after a null-body comment: expected both verdicts, got [$summary]"
  fails=$((fails + 1))
fi

if [ "$fails" -gt 0 ]; then
  echo "::error::$fails placeholder-link case(s) failed"
  exit 1
fi
echo "All placeholder-link cases passed."
