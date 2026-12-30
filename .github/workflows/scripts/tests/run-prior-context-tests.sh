#!/usr/bin/env bash
# Tests for claude-code-review.yml's "Fetch prior claude[bot] review comments"
# step, which gives the reviewer its earlier findings and verdicts, and the
# author's replies. The step runs with no checkout, so its script is inline:
# this suite extracts it and runs it against a stub `gh`, which feeds sample
# comments through the step's own `--jq` filters.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
WORKFLOW="$ROOT/.github/workflows/claude-code-review.yml"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# The step's `run:` block, without its YAML indentation.
awk '/^      - name: Fetch prior claude\[bot\] review comments$/ { step = 1; next }
     step && /^        run: \|$/ { run = 1; next }
     run && /^ {0,9}[^ ]/ { exit }
     run { sub(/^ {10}/, ""); print }' "$WORKFLOW" > "$TMP/step.sh"
grep -q '^REVIEWS=' "$TMP/step.sh" || { echo "::error::could not extract the step from $WORKFLOW"; exit 1; }

mkdir "$TMP/bin"
cat > "$TMP/bin/gh" <<'EOF'
#!/usr/bin/env bash
# Stub for `gh api --paginate <path> --jq <filter>`: one page of comments.
case "$3" in
  "repos/o/r/issues/7/comments?per_page=100") page="$ISSUE_COMMENTS" ;;
  "repos/o/r/pulls/7/comments?per_page=100") page="$REVIEW_COMMENTS" ;;
  *) echo "stub gh: unexpected call: $*" >&2; exit 2 ;;
esac
jq -c "$5" "$page"
EOF
chmod +x "$TMP/bin/gh"

fails=0
ok() { echo "ok   $1"; }
fail() { echo "::error::$1"; fails=$((fails + 1)); }

# comment ID LOGIN TYPE ASSOCIATION BODY-FILE: an issue comment.
comment() {
  jq -n --arg id "$1" --arg login "$2" --arg type "$3" --arg role "$4" --rawfile body "$5" \
    '{user: {login: $login, type: $type}, author_association: $role, body: $body,
      created_at: "2026-12-30T00:00:0\($id)Z", html_url: "https://x.test/c\($id)"}'
}
# text FILE START END LENGTH: START, filler up to LENGTH characters, then END.
text() {
  local filler
  printf -v filler '%*s' "$(($4 - ${#2} - ${#3} - 2))" ''
  printf '%s\n%s\n%s' "$2" "${filler// /x}" "$3" > "$TMP/$1"
  echo "$TMP/$1"
}
# context: run the step on issue.json and review.json, and print its output.
context() {
  : > "$TMP/output"
  # `bash -e`, as the runner runs a `run:` step with no `shell:` key.
  PATH="$TMP/bin:$PATH" ISSUE_COMMENTS="$TMP/issue.json" REVIEW_COMMENTS="$TMP/review.json" \
    REPO=o/r PR_NUMBER=7 GITHUB_OUTPUT="$TMP/output" bash -e "$TMP/step.sh"
  # Without the first and last line, which hold the random delimiter.
  sed '1d;$d' "$TMP/output"
}
# expect NAME PRESENT|ABSENT TEXT
expect() {
  local found=ABSENT
  if [[ "$got" == *"$3"* ]]; then found=PRESENT; fi
  if [ "$found" = "$2" ]; then ok "$1"; else fail "$1: '$3' is $found"; fi
}

# Two long reviews, as on the pull request of gha#3256, and one reply. The
# newer review and the reply arrive whole, and the older review is cut.
echo '[]' > "$TMP/review.json"
{
  comment 1 'github-actions[bot]' Bot NONE "$(text a '### Verdict old' 'end of old' 10396)"
  comment 2 'github-actions[bot]' Bot NONE "$(text b '### Verdict new' 'end of new' 7825)"
  comment 3 author User MEMBER "$(text c 'Rebuttal' 'end of reply' 3000)"
} | jq -s . > "$TMP/issue.json"
got="$(context)"
expect "a reply after two long reviews arrives" PRESENT 'end of reply'
expect "the newer review arrives whole" PRESENT 'end of new'
expect "the older review is there" PRESENT '### Verdict old'
expect "the older review is cut" ABSENT 'end of old'
expect "the cut is stated" PRESENT '... (the rest is cut)'
expect "a reply names its author and link" PRESENT '=== Reply by author posted 2026-12-30T00:00:03Z at https://x.test/c3 ==='
if [[ "$got" == *'Verdict old'*'Verdict new'*'Rebuttal'* ]]; then
  ok "the oldest review comes first, and the replies last"
else
  fail "the parts are out of order"
fi

# Among the replies, the newest that fit are kept.
{
  comment 1 author User OWNER "$(text a 'first reply' 'end of first' 100)"
  comment 2 author User OWNER "$(text b 'second reply' 'end of second' 7000)"
  comment 3 author User OWNER "$(text c 'third reply' 'end of third' 4000)"
} | jq -s . > "$TMP/issue.json"
got="$(context)"
expect "the newest reply arrives whole" PRESENT 'end of third'
expect "the reply before it is cut" ABSENT 'end of second'
expect "no reply older than a cut one is kept" ABSENT 'first reply'

# Each part has a limit, so no part can fill the prompt.
{
  comment 1 'claude[bot]' Bot NONE "$(text a '### Verdict' 'end of review' 60000)"
  comment 2 author User OWNER "$(text b 'Rebuttal' 'end of reply' 60000)"
} | jq -s . > "$TMP/issue.json"
jq -n --rawfile body "$(text c 'Finding' 'end of finding' 60000)" \
  '[{user: {login: "claude[bot]"}, path: "f.R", line: 3, body: $body}]' > "$TMP/review.json"
got="$(context)"
for part in '=== Inline finding on f.R:3 ===' '### Verdict' 'Rebuttal'; do
  expect "with three long parts, there is still a part" PRESENT "$part"
done
filler="${got//[^x]/}"
if [ "${#filler}" -gt 39000 ] && [ "${#filler}" -lt 40000 ]; then
  ok "the three parts together keep to 40,000 characters"
else
  fail "the three parts hold ${#filler} characters of filler"
fi

# What the filters leave out.
echo '[]' > "$TMP/review.json"
printf '### Verdict\nmine' > "$TMP/human"
printf 'Cost: one dollar' > "$TMP/cost"
printf '### Verdict\nReady' > "$TMP/ready"
{
  comment 1 'github-actions[bot]' Bot NONE "$TMP/ready"
  comment 2 stranger User NONE "$TMP/human"
  comment 3 'github-actions[bot]' Bot NONE "$TMP/cost"
  # A null body must not stop the filter before the next verdict (gha#2283).
  jq -n '{user: {login: "github-actions[bot]", type: "Bot"}, body: null}'
  comment 5 'claude[bot]' Bot NONE "$TMP/ready"
} | jq -s . > "$TMP/issue.json"
got="$(context)"
expect "the verdict before a null body" PRESENT '=== Summary posted 2026-12-30T00:00:01Z at https://x.test/c1 ==='
expect "the verdict after a null body" PRESENT '=== Summary posted 2026-12-30T00:00:05Z at https://x.test/c5 ==='
expect "a bot comment with no verdict is left out" ABSENT 'one dollar'
expect "a stranger's comment is left out" ABSENT 'mine'

# On a first review there is no prior context at all.
echo '[]' > "$TMP/issue.json"
got="$(context)"
if [ -z "$got" ]; then ok "no comments give no context"; else fail "no comments gave [$got]"; fi

if [ "$fails" -gt 0 ]; then
  echo "::error::$fails prior-context case(s) failed"
  exit 1
fi
echo "All prior-context cases passed."
