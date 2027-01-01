#!/usr/bin/env bash
# Offline tests for the commit an OpenCode review names (gha#2559).
# They run three steps of opencode-code-review.yml against a stub `gh`:
# the one that resolves the PR head, the one that composes the prompt, and
# the one that re-reads the head before the review is posted.
# They also run the step that reports a review job that ended without a
# result (gha#2904), which needs the same stub.
#
# Steps are extracted by line scan, as run-opencode-prep-diff-tests.sh does,
# because the self-test job installs only bash/jq.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
workflow="${OPENCODE_WORKFLOW:-$here/../../opencode-code-review.yml}"

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

fail() {
  echo "FAIL: $*" >&2
  exit 1
}

# extract <step name> <file>: writes the step's run block to <file>.sh and the
# whole step to <file>.yml.
extract() {
  awk -v want="      - name: $1" -v script="$2.sh" -v step="$2.yml" '
    /^      - name: / { in_step = ($0 == want); in_body = 0 }
    /^  [a-z]/ { in_step = 0 }
    !in_step { next }
    { print > step }
    /^        run: \|/ { in_body = 1; next }
    in_body { sub(/^          /, ""); print > script }
  ' "$workflow"
  [[ -s "$2.sh" ]] || fail "could not extract the run block of '$1'"
  bash -n "$2.sh" || fail "the run block of '$1' does not parse"
}

extract 'Resolve the PR head commit' "$tmp/resolve"
extract 'Compose prompt file' "$tmp/prompt"
extract 'Check that the PR head has not moved' "$tmp/recheck"
extract 'Say on the PR that the review job ended without a result' "$tmp/lost"

# A dispatched run must check out the head it reviews, so the head is resolved
# first and the checkout names it (Morrison-Lab/ai-config#7207).
line_of() { grep -nFx "      - name: $1" "$workflow" | head -1 | cut -d: -f1; }
resolve_line="$(line_of 'Resolve the PR head commit')"
checkout_line="$(line_of 'Checkout repository')"
[[ -n "$resolve_line" && -n "$checkout_line" && "$resolve_line" -lt "$checkout_line" ]] \
  || fail "the PR head is not resolved before the checkout"
awk -v want='      - name: Checkout repository' '
  /^      - name: / { in_step = ($0 == want) } in_step { print }' "$workflow" > "$tmp/checkout.yml"
grep -qF "ref: \${{ github.event_name == 'workflow_dispatch' && steps.resolve-head.outputs.head-sha || '' }}" \
  "$tmp/checkout.yml" || fail "a dispatched run does not check out the PR head"
grep -qF 'preflight-secret' "$tmp/resolve.yml" \
  && fail "the head step runs before the key check, so it cannot depend on it"
echo "ok: a dispatched run checks out the PR head"

old=1111111111111111111111111111111111111111
new=2222222222222222222222222222222222222222

# The stub answers `gh pr view` with LIVE_HEAD, or fails when it is `error`,
# and saves the body of a comment.
mkdir "$tmp/bin"
cat > "$tmp/bin/gh" <<'STUB'
#!/usr/bin/env bash
if [[ "$*" == 'pr comment 7 --repo o/r --body '* ]]; then
  printf '%s' "$7" > "$COMMENT_FILE"
  exit "${COMMENT_EXIT:-0}"
fi
if [[ "$*" == 'api repos/o/r/issues/7/comments --silent -f body='* ]]; then
  printf '%s' "${5#body=}" > "$COMMENT_FILE"
  exit "${COMMENT_EXIT:-0}"
fi
[[ "$*" == "pr view 7 --repo o/r --json headRefOid --jq .headRefOid" ]] || {
  echo "unexpected gh call: $*" >&2
  exit 64
}
[[ "$LIVE_HEAD" != error ]] || exit 1
printf '%s\n' "$LIVE_HEAD"
STUB
chmod +x "$tmp/bin/gh"

export PATH="$tmp/bin:$PATH" GITHUB_OUTPUT="$tmp/output" REPO=o/r PR_NUMBER=7 GH_TOKEN=x
export COMMENT_FILE="$tmp/comment" RUN_URL=https://example.invalid/runs/9
# What a step must never read: the merge ref (gha#852).
export GITHUB_SHA=3333333333333333333333333333333333333333

# expect <name> <script> <wanted exit> <wanted output line, or none>
expect() {
  local rc=0
  : > "$GITHUB_OUTPUT"
  bash "$2" > "$tmp/log" 2>&1 || rc=$?
  if [[ "$3" == 0 && "$rc" != 0 ]] || [[ "$3" != 0 && "$rc" == 0 ]]; then
    cat "$tmp/log" >&2
    fail "[$1] exit $rc, wanted $3"
  fi
  [[ "$(cat "$GITHUB_OUTPUT")" == "$4" ]] ||
    fail "[$1] output '$(cat "$GITHUB_OUTPUT")', wanted '$4'"
  echo "pass [$1]"
}

# Which commit is reviewed.
EVENT_HEAD_SHA="$old" LIVE_HEAD="$new" expect 'event head' "$tmp/resolve.sh" 0 "head-sha=$old"
EVENT_HEAD_SHA='' LIVE_HEAD="$new" expect 'dispatch reads the PR' "$tmp/resolve.sh" 0 "head-sha=$new"
EVENT_HEAD_SHA='' LIVE_HEAD=null expect 'no head' "$tmp/resolve.sh" 1 ''
EVENT_HEAD_SHA='' LIVE_HEAD=error expect 'head lookup fails' "$tmp/resolve.sh" 1 ''

# Whether the review may be posted.
HEAD_SHA="$old" LIVE_HEAD="$old" expect 'head unchanged' "$tmp/recheck.sh" 0 'stale=false'
[[ ! -e "$COMMENT_FILE" ]] || fail 'a skip notice was posted for an unchanged head'
HEAD_SHA="$old" LIVE_HEAD="$new" expect 'head moved' "$tmp/recheck.sh" 0 'stale=true'
# ai-code-review.yml must read the notice as no review delivered.
delivery="$(printf '%s\0' "$(cat "$COMMENT_FILE")" | bash "$here/../classify-review-delivery.sh")"
[[ "$delivery" == $'delivered=false\nreason=opencode-skipped' ]] ||
  fail "the skip notice classifies as: $delivery"
grep -q "$old.*$new" "$COMMENT_FILE" || fail 'the skip notice does not name both heads'
HEAD_SHA="$old" LIVE_HEAD="$new" COMMENT_EXIT=1 expect 'skip notice fails to post' "$tmp/recheck.sh" 1 ''
HEAD_SHA="$old" LIVE_HEAD=null expect 're-read is empty' "$tmp/recheck.sh" 1 ''
HEAD_SHA="$old" LIVE_HEAD=error expect 're-read fails' "$tmp/recheck.sh" 1 ''

# A review job that ended without a result.
rm -f "$COMMENT_FILE"
expect 'lost review is reported' "$tmp/lost.sh" 0 ''
delivery="$(printf '%s\0' "$(cat "$COMMENT_FILE")" | bash "$here/../classify-review-delivery.sh")"
[[ "$delivery" == $'delivered=false\nreason=opencode-failure' ]] ||
  fail "the lost-review notice classifies as: $delivery"
COMMENT_EXIT=1 expect 'lost-review notice fails to post' "$tmp/lost.sh" 0 ''
grep -q '::warning::Could not post' "$tmp/log" || fail 'a notice that was not posted gave no warning'
grep -qF "if: needs.review.result == 'failure' && needs.review.outputs.kind == ''" "$tmp/lost.yml" ||
  fail 'the lost-review notice does not depend on an unreported failure'
grep -qF "      kind: \${{ steps.classify.outputs.kind }}" "$workflow" ||
  fail 'the review job does not output the kind it reported'

# The prompt names that commit in its first line and in both review-data
# templates, and names no other.
printf 'a.qmd\n' > "$tmp/names"
: > "$GITHUB_OUTPUT"
GITHUB_WORKSPACE="$tmp" DIFF_FILE="$tmp/pr.diff" HEAD_SHA="$old" \
  NAMES_FILE="$tmp/names" DIFF_TRUNCATED=0 DIFF_TRIMMED=0 DIFF_GENERATED=0 DIFF_DELETED_DATA=0 PROMPT_ADDENDUM='' bash "$tmp/prompt.sh"
prompt="$(sed -n 's/^prompt-file=//p' "$GITHUB_OUTPUT")"
[[ -s "$prompt" ]] || fail 'no prompt was written'
[[ "$(head -n 1 "$prompt")" == *"at head commit $old." ]] || fail 'the first line does not name the head commit'
[[ "$(grep -c '"commit_sha":' "$prompt")" -eq 2 ]] || fail 'wanted two commit_sha templates'
[[ "$(grep -cxF "  \"commit_sha\": \"$old\"," "$prompt")" -eq 2 ]] || fail 'a commit_sha template does not hold the head commit'
[[ "$(grep -oE '[0-9a-f]{40}' "$prompt" | sort -u)" == "$old" ]] || fail 'the prompt names another commit'
rm -f "$prompt"
echo 'pass [prompt names the reviewed commit]'

# The wiring between the steps, which running them one at a time can't show.
# shellcheck disable=SC2016
{
  source_line='HEAD_SHA: ${{ steps.resolve-head.outputs.head-sha }}'
  event_line='EVENT_HEAD_SHA: ${{ github.event.pull_request.head.sha }}'
}
for step in prompt recheck; do
  grep -qF "          $source_line" "$tmp/$step.yml" || fail "the $step step does not take the resolved head"
done
grep -qF "          $event_line" "$tmp/resolve.yml" || fail 'the resolve step does not read the event head'
if grep -hv '^ *#' "$tmp"/{resolve,prompt,recheck}.yml | grep -E 'github\.sha|GITHUB_SHA'; then
  fail 'a step reads the merge ref'
fi
# Fail closed: an unset `stale` must not post.
report="$(sed -n '/^      - name: Classify and report OpenCode review result$/,/^        uses:/p' "$workflow")"
[[ "$report" == *"steps.head-check.outputs.stale == 'false'"* ]] ||
  fail 'the review is posted without checking that the head is unchanged'
grep -qF "!fromJSON(needs.review.outputs.stale || 'false')" "$workflow" ||
  fail 'require-review passes on a review that was not posted'
# A review that a newer run cancelled skips require-review (gha#2813).
grep -qF "needs.review.result != 'cancelled' &&" "$workflow" ||
  fail 'require-review fails on a review that a newer run cancelled'
grep -qF "stale: \${{ steps.head-check.outputs.stale == 'true' }}" "$workflow" ||
  fail 'the review job does not output stale'

# The head is read before the diff. Read after it, a push in between would put
# the new head's name on a review of the old diff.
order="$(grep -nE '^      - name: (Resolve the PR head commit|Capture diff and changed-file list|Run OpenCode review|Check that the PR head has not moved|Classify and report OpenCode review result)$' "$workflow" | sed 's/^[0-9]*: *- name: //')"
wanted='Resolve the PR head commit
Capture diff and changed-file list
Run OpenCode review
Check that the PR head has not moved
Classify and report OpenCode review result'
[[ "$order" == "$wanted" ]] || fail "the steps run in the wrong order:
$order"
echo 'pass [wiring]'

echo 'All opencode head commit scenarios passed.'
