#!/usr/bin/env bash
# Exercises select-claude-token.sh offline, with a fake `claude` that answers
# by the candidate's prefix (gha#2297). Wired into _selftest.yml's
# `select-claude-token` job.
#
# The cases to keep if this suite is ever trimmed are the fail-safe ones: a
# single token is chosen without a probe, and a list where nothing answers
# falls back to the first token. Those are what make the selector unable to
# block a run that would have worked before it existed.
#
# Usage: bash .github/workflows/scripts/tests/run-select-claude-token-tests.sh
set -euo pipefail

script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd "$script_dir/../../../.." && pwd)"
select_script="$repo_root/.github/workflows/scripts/select-claude-token.sh"

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

# The fake CLI logs each token it is asked about, so the suite can assert
# which candidates were probed and in what order.
fake="$tmp/claude"
cat > "$fake" <<'FAKE'
#!/usr/bin/env bash
echo "$CLAUDE_CODE_OAUTH_TOKEN" >> "$FAKE_LOG"
if [[ -n "${ANTHROPIC_API_KEY-}" ]]; then
  echo '{"type":"result","is_error":false,"result":"API key leaked into probe"}'
  exit 0
fi
case "$CLAUDE_CODE_OAUTH_TOKEN" in
  ok-*)   echo '{"type":"result","subtype":"success","is_error":false,"result":"OK"}' ;;
  lim-*)  echo '{"type":"result","is_error":true,"api_error_status":429,"result":"5-hour limit reached"}'; exit 1 ;;
  txt-*)  echo '{"type":"result","is_error":true,"result":"Claude AI usage limit reached|1764720000"}'; exit 1 ;;
  hit-*)  echo '{"type":"result","is_error":true,"result":"You have hit your limit, resets 3pm"}'; exit 1 ;;
  bad-*)  echo '{"type":"result","is_error":true,"api_error_status":401,"result":"Not logged in"}'; exit 1 ;;
  net-*)  echo 'connect ECONNREFUSED' >&2; exit 1 ;;
  slow-*) sleep 5; echo '{"type":"result","is_error":false,"result":"OK"}' ;;
  *)      echo '{"type":"result","is_error":true,"api_error_status":500,"result":"overloaded"}'; exit 1 ;;
esac
FAKE
chmod +x "$fake"

failures=0
cases=0

# run <name> <candidates> <want-index> <want-status> <want-probed>
# want-probed is the space-separated list of tokens the fake must have seen.
run() {
  local name="$1" candidates="$2" want_index="$3" want_status="$4" want_probed="$5"
  local out log stdout got_index got_status got_token got_probed want_token
  cases=$((cases + 1))
  out="$tmp/out-$cases"
  log="$tmp/log-$cases"
  : > "$out"
  : > "$log"
  stdout="$(CANDIDATE_TOKENS="$candidates" CLAUDE_BIN="$fake" FAKE_LOG="$log" \
    PROBE_TIMEOUT=2 ANTHROPIC_API_KEY=sk-should-not-reach-probe \
    GITHUB_OUTPUT="$out" bash "$select_script")"
  got_index="$(sed -n 's/^index=//p' "$out")"
  got_status="$(sed -n 's/^status=//p' "$out")"
  got_token="$(sed -n 's/^token=//p' "$out")"
  got_probed="$(paste -sd' ' "$log")"
  want_token=''
  if [[ -n "$want_index" ]]; then
    want_token="$(printf '%s' "$candidates" | tr ',[:space:]' '\n' | sed '/^$/d' | awk '!seen[$0]++' | sed -n "${want_index}p")"
  fi
  if [[ "$got_index" != "$want_index" || "$got_status" != "$want_status" || "$got_token" != "$want_token" || "$got_probed" != "$want_probed" ]]; then
    echo "::error::$name: want index=$want_index status=$want_status token=$want_token probed=[$want_probed]; got index=$got_index status=$got_status token=$got_token probed=[$got_probed]"
    failures=$((failures + 1))
    return
  fi
  # Every candidate is masked, and no candidate is printed outside a mask
  # command.
  local c
  while IFS= read -r c; do
    [[ -n "$c" ]] || continue
    if ! grep -qxF "::add-mask::$c" <<< "$stdout"; then
      echo "::error::$name: candidate $c was not masked"
      failures=$((failures + 1))
    fi
    if grep -v '^::add-mask::' <<< "$stdout" | grep -qF "$c"; then
      echo "::error::$name: candidate $c was printed outside a mask command"
      failures=$((failures + 1))
    fi
  done < <(printf '%s\n' "$candidates" | tr ',[:space:]' '\n')
}

run "nothing configured" "" "" no-candidates ""
run "one token is used without a probe" "lim-a" 1 single ""
run "one token listed twice is still one" $'lim-a\nlim-a' 1 single ""
run "first available wins and later ones are not probed" $'ok-a\nok-b' 1 available "ok-a"
run "a 429 falls through to the next" $'lim-a\nok-b\nok-c' 2 available "lim-a ok-b"
run "a usage-limit message without a status falls through" $'txt-a\nok-b' 2 available "txt-a ok-b"
run "a hit-your-limit message counts as exhausted" $'hit-a\nnet-b\nok-c' 3 available "hit-a net-b ok-c"
run "an exhausted token loses to a later inconclusive one" $'hit-a\nnet-b' 2 inconclusive "hit-a net-b"
run "an auth rejection falls through" $'bad-a\nok-b' 2 available "bad-a ok-b"
run "commas and spaces separate candidates too" "lim-a, ok-b" 2 available "lim-a ok-b"
run "a duplicate is probed once" $'lim-a\nlim-a\nok-b' 2 available "lim-a ok-b"
run "nothing answers: first inconclusive wins over a 429" $'lim-a\nnet-b\nbad-c' 2 inconclusive "lim-a net-b bad-c"
run "a timeout is inconclusive" $'lim-a\nslow-b' 2 inconclusive "lim-a slow-b"
run "an unknown error is inconclusive" $'lim-a\nweird-b' 2 inconclusive "lim-a weird-b"
run "everything exhausted or rejected: token 1, as before" $'lim-a\nbad-b\ntxt-c' 1 none-available "lim-a bad-b txt-c"

# --count prints the number of distinct candidates and probes nothing.
cases=$((cases + 1))
count="$(CANDIDATE_TOKENS=$'a\n\nb, a\tc' CLAUDE_BIN=/nonexistent bash "$select_script" --count)"
if [[ "$count" -ne 3 ]]; then
  echo "::error::--count: want 3, got $count"
  failures=$((failures + 1))
fi

# A CLI that is missing altogether leaves every probe inconclusive, so the
# first token is chosen and the run goes ahead as it did before.
cases=$((cases + 1))
out="$tmp/out-missing"
: > "$out"
CANDIDATE_TOKENS=$'x\ny' CLAUDE_BIN="$tmp/no-such-claude" GITHUB_OUTPUT="$out" \
  bash "$select_script" > /dev/null
if [[ "$(sed -n 's/^index=//p' "$out")" != 1 || "$(sed -n 's/^status=//p' "$out")" != inconclusive ]]; then
  echo "::error::missing CLI: want index=1 status=inconclusive; got $(paste -sd' ' "$out")"
  failures=$((failures + 1))
fi

if [[ "$failures" -gt 0 ]]; then
  echo "select-claude-token: $failures failure(s) across $cases case(s)"
  exit 1
fi
echo "select-claude-token: all $cases cases passed"
