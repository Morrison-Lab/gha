#!/usr/bin/env bash
# Pick the first usable Claude OAuth token from an ordered list (gha#2297).
#
# Usage:
#   select-claude-token.sh           select a token, writing outputs
#   select-claude-token.sh --count   print how many distinct candidates there are
#
# Environment:
#   CANDIDATE_TOKENS  the candidates in priority order, separated by newlines,
#                     spaces, tabs or commas. Never passed on argv, which is
#                     readable through `ps` (check-credential-shape.sh's reason).
#   CLAUDE_BIN        the Claude Code CLI used to probe (default: claude).
#   PROBE_MODEL       the model a probe asks (default: haiku).
#   PROBE_TIMEOUT     seconds before a probe counts as inconclusive (default: 90).
#   GITHUB_OUTPUT     where outputs go; optional, so tests can run standalone.
#
# Outputs: token (the chosen value), index (1-based position in the list),
# count, and status:
#   no-candidates   nothing configured; token and index are empty.
#   single          one candidate; it is chosen with no probe, so a repository
#                   with one token behaves exactly as before and spends nothing.
#   available       the chosen candidate answered a probe without error.
#   inconclusive    none answered, and the chosen one failed for a reason that
#                   is neither a 429 nor an auth rejection (a network error, a
#                   timeout, a CLI that would not start).
#   none-available  every candidate was out of quota or rejected; the first is
#                   chosen, which is today's behavior, so the caller's existing
#                   quota-skip path reports it.
#
# The selection never fails the job: a wrong answer here can only reorder the
# candidates, never block a run that would have worked with the first one.
set -euo pipefail

GITHUB_OUTPUT="${GITHUB_OUTPUT:-/dev/null}"
CLAUDE_BIN="${CLAUDE_BIN:-claude}"
PROBE_MODEL="${PROBE_MODEL:-haiku}"
PROBE_TIMEOUT="${PROBE_TIMEOUT:-90}"

# Split on any separator, drop empties, and keep the first copy of each value,
# so the same token listed twice (the packed secret and a numbered one) is
# probed once.
candidates=()
while IFS= read -r line; do
  [[ -n "$line" ]] || continue
  seen=false
  for c in "${candidates[@]+"${candidates[@]}"}"; do
    if [[ "$c" == "$line" ]]; then seen=true; break; fi
  done
  [[ "$seen" == true ]] || candidates+=("$line")
done < <(printf '%s\n' "${CANDIDATE_TOKENS-}" | tr ',[:space:]' '\n')
count=${#candidates[@]}

if [[ "${1-}" == "--count" ]]; then
  echo "$count"
  exit 0
fi

# Mask every candidate before anything else can print one. The secret that
# holds a packed list is masked whole by Actions, and line by line, but a
# numbered secret appended to it is masked only under its own name.
for c in "${candidates[@]+"${candidates[@]}"}"; do
  echo "::add-mask::$c"
done

emit() {
  # $1 index (1-based, or empty), $2 status
  local token=''
  if [[ -n "$1" ]]; then token="${candidates[$(($1 - 1))]}"; fi
  {
    echo "token=$token"
    echo "index=$1"
    echo "count=$count"
    echo "status=$2"
  } >> "$GITHUB_OUTPUT"
}

if [[ "$count" -eq 0 ]]; then
  emit '' no-candidates
  echo "No Claude OAuth token is configured."
  exit 0
fi
if [[ "$count" -eq 1 ]]; then
  emit 1 single
  echo "One Claude OAuth token is configured; using it without a probe."
  exit 0
fi

# classify <result-file>: available, exhausted, invalid or inconclusive.
# Reads the last JSON object the CLI printed. api_error_status is the
# structured field (Claude Code 2.1.334 printed api_error_status:401 and
# is_error:true for a fake token, measured 2026-12-02); the text match is a
# backstop for a 429 that arrives without it, and the same words
# check-review-execution.sh's quota notices carry.
classify() {
  local result
  result="$(jq -s 'map(objects) | last // empty' "$1" 2>/dev/null || true)"
  if [[ -z "$result" || "$result" == "null" ]]; then
    echo inconclusive
    return
  fi
  local is_error status text
  # Not `.is_error // ...`: jq's `//` treats false as empty, which would read
  # every successful probe as missing (the gha#511 trap).
  is_error="$(jq -r 'if has("is_error") then .is_error else "missing" end' <<< "$result")"
  status="$(jq -r '.api_error_status // empty' <<< "$result")"
  text="$(jq -r '(.result // "") | tostring' <<< "$result")"
  if [[ "$is_error" == "false" ]]; then
    echo available
  elif [[ "$status" == "429" ]] || grep -qiE 'usage limit|limit reached|hit your limit|rate.?limit' <<< "$text"; then
    echo exhausted
  elif [[ "$status" == "401" || "$status" == "403" ]]; then
    echo invalid
  else
    echo inconclusive
  fi
}

workdir="$(mktemp -d)"
trap 'rm -rf "$workdir"' EXIT

first_inconclusive=''
for i in "${!candidates[@]}"; do
  n=$((i + 1))
  home="$workdir/home-$n"
  mkdir -p "$home"
  out="$workdir/probe-$n.json"
  # An empty home and working directory, so the probe reads no settings,
  # plugins or session state, and two runs on one shared runner home cannot
  # collide (gha#1704). ANTHROPIC_API_KEY is removed so the probe can only
  # authenticate with the candidate.
  # The token is exported inside the subshell rather than given to `env` as
  # NAME=value, which would put it on that process's argv.
  (
    cd "$home"
    unset ANTHROPIC_API_KEY
    export HOME="$home"
    export CLAUDE_CODE_OAUTH_TOKEN="${candidates[$i]}"
    export CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1
    timeout "$PROBE_TIMEOUT" "$CLAUDE_BIN" -p 'Reply with the single word OK.' \
      --model "$PROBE_MODEL" --max-turns 1 --output-format json \
      > "$out" 2> "$workdir/probe-$n.err"
  ) || true
  verdict="$(classify "$out")"
  echo "Token $n of $count: $verdict."
  case "$verdict" in
    available)
      emit "$n" available
      exit 0
      ;;
    inconclusive)
      [[ -n "$first_inconclusive" ]] || first_inconclusive="$n"
      ;;
  esac
done

if [[ -n "$first_inconclusive" ]]; then
  emit "$first_inconclusive" inconclusive
  echo "::warning::No Claude OAuth token answered a probe; using token $first_inconclusive of $count, whose probe failed for a reason other than quota or auth."
else
  emit 1 none-available
  echo "::warning::Every Claude OAuth token is out of quota or rejected; using token 1 of $count, so the run reports the quota skip as before."
fi
