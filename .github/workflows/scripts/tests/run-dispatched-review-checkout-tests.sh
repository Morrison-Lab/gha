#!/usr/bin/env bash
# Offline tests for the commit that a Gemini or Antigravity review started by
# hand checks out (gha#2835). They run each workflow's fork guard and its
# head step against a stub `gh`, then read how the checkout uses the result.
#
# Steps are extracted by line scan, as run-opencode-head-sha-tests.sh does,
# because the self-test job installs only bash/jq.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
workflows="${REVIEW_WORKFLOWS:-$here/../..}"

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

fail() {
  echo "FAIL: $*" >&2
  exit 1
}

# extract <workflow> <step name> <file>: writes the whole step to <file>.yml
# and its run block, if any, to <file>.sh.
extract() {
  : > "$3.sh"
  awk -v want="      - name: $2" -v script="$3.sh" -v step="$3.yml" '
    /^      - name: / { in_step = ($0 == want); in_body = 0 }
    /^      #/ { if (!in_body) in_step = 0 }
    !in_step { next }
    { print > step }
    /^        run: \|/ { in_body = 1; next }
    in_body { sub(/^          /, ""); print > script }
  ' "$1"
  [[ -s "$3.yml" ]] || fail "$1 has no step '$2'"
  bash -n "$3.sh" || fail "the run block of '$2' in $1 does not parse"
}

mkdir "$tmp/bin"
cat > "$tmp/bin/gh" <<'STUB'
#!/usr/bin/env bash
case "$*" in
  "pr view 7 --repo o/r --json headRefOid --jq .headRefOid")
    [[ "$LIVE_HEAD" != error ]] || exit 1
    printf '%s\n' "$LIVE_HEAD" ;;
  "pr view 7 --repo o/r --json isCrossRepository,"*)
    printf '{"isCrossRepository":%s,"labels":[{"name":"safe-to-test"}],"author":{"login":"a"},"state":"OPEN","closed":false}\n' "$IS_FORK" ;;
  "issue comment 7 "*) ;;
  *)
    echo "unexpected gh call: $*" >&2
    exit 64 ;;
esac
STUB
chmod +x "$tmp/bin/gh"

export PATH="$tmp/bin:$PATH" GITHUB_OUTPUT="$tmp/output" REPO=o/r PR_NUMBER=7 GH_TOKEN=x
export RUN_URL=https://example.invalid/runs/9
head=1111111111111111111111111111111111111111

# output <script>: runs it with an empty output file and prints that file.
output() {
  : > "$GITHUB_OUTPUT"
  bash "$1" > "$tmp/log" 2>&1 || return 1
  cat "$GITHUB_OUTPUT"
}

ref="          ref: \${{ steps.resolve-head.outputs.head-sha || '' }}"
for agent in gemini antigravity; do
  workflow="$workflows/$agent-code-review.yml"
  extract "$workflow" 'Guard dispatched reviews against fork PRs' "$tmp/guard"
  extract "$workflow" 'Resolve the PR head commit' "$tmp/resolve"
  extract "$workflow" 'Checkout repository' "$tmp/checkout"

  [[ "$(LIVE_HEAD="$head" output "$tmp/resolve.sh")" == "head-sha=$head" ]] ||
    fail "$agent: the head step does not output the PR's head"
  if LIVE_HEAD=null output "$tmp/resolve.sh"; then
    fail "$agent: a missing head passes, so the default branch would be reviewed"
  fi
  if LIVE_HEAD=error output "$tmp/resolve.sh"; then
    fail "$agent: a failed head lookup passes"
  fi

  # On pull_request the head step does not run, which leaves `ref` empty.
  grep -qF "github.event_name == 'workflow_dispatch'" "$tmp/resolve.yml" ||
    fail "$agent: the head step runs on events other than workflow_dispatch"
  grep -qxF "$ref" "$tmp/checkout.yml" ||
    fail "$agent: a dispatched run does not check out the PR's head"
  order="$(grep -nE '^      - name: (Guard dispatched reviews against fork PRs|Resolve the PR head commit|Checkout repository)$' "$workflow" |
    sed 's/^[0-9]*: *- name: //')"
  [[ "$order" == $'Guard dispatched reviews against fork PRs\nResolve the PR head commit\nCheckout repository' ]] ||
    fail "$agent: the steps run in the wrong order: $order"
  echo "pass [$agent checks out the PR's head]"
done

# A fork's files are never checked out by hand. Gemini blocks the fork, and
# Antigravity, which reviews a labeled fork, skips the head step for it.
extract "$workflows/gemini-code-review.yml" 'Guard dispatched reviews against fork PRs' "$tmp/gemini"
extract "$workflows/antigravity-code-review.yml" 'Guard dispatched reviews against fork PRs' "$tmp/antigravity"
IS_FORK=true output "$tmp/gemini.sh" | grep -qx 'blocked=true' ||
  fail 'gemini: a dispatched review of a fork is not blocked'
if grep -q 'unexpected gh call' "$tmp/log"; then
  fail "gemini: the guard's notice was not posted: $(cat "$tmp/log")"
fi
[[ "$(IS_FORK=true output "$tmp/antigravity.sh")" == $'fork=true\nblocked=false' ]] ||
  fail "antigravity: the guard does not say that the PR is a fork's"
[[ "$(IS_FORK=false output "$tmp/antigravity.sh")" == $'fork=false\nblocked=false' ]] ||
  fail "antigravity: the guard does not say that the PR is not a fork's"
extract "$workflows/antigravity-code-review.yml" 'Resolve the PR head commit' "$tmp/resolve"
grep -qF "steps.dispatch-guard.outputs.fork != 'true'" "$tmp/resolve.yml" ||
  fail "antigravity: a dispatched run checks out a fork's head"
echo "pass [a fork's head is not checked out]"

echo 'All dispatched review checkout scenarios passed.'
