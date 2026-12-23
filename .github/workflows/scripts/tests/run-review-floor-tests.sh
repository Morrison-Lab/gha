#!/usr/bin/env bash
# Offline tests for check-review-execution.sh's Stopping Point strip and
# minimum-length floor (ai-config#1736). Each case builds its execution file
# at run time, so no fixture is committed.
set -uo pipefail

SCRIPT="$(cd "$(dirname "$0")/.." && pwd)/check-review-execution.sh"
fails=0
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

# make_exec <file> <review text>: one assistant text block plus a result event.
make_exec() {
  jq -n --arg text "$2" '[
    {type: "system", subtype: "init"},
    {type: "assistant", message: {content: [{type: "text", text: $text}]}},
    {type: "result", subtype: "success", is_error: false, num_turns: 3,
     total_cost_usd: 1.0, permission_denials_count: 0}
  ]' > "$1"
}

# run_case <name> <min chars or empty> <expected exit> <review text> [needle]
run_case() {
  local name="$1" min="$2" want="$3" text="$4" needle="${5:-}"
  local exec_file="$work/$name.json" out="$work/$name.out" gh_out="$work/$name.gho"
  make_exec "$exec_file" "$text"
  : > "$gh_out"
  if [[ -n "$min" ]]; then
    MIN_REVIEW_CHARS="$min" GITHUB_OUTPUT="$gh_out" bash "$SCRIPT" "$exec_file" > "$out" 2>&1
  else
    GITHUB_OUTPUT="$gh_out" bash "$SCRIPT" "$exec_file" > "$out" 2>&1
  fi
  local got=$?
  if [[ "$got" != "$want" ]]; then
    echo "FAIL $name: exit $got, wanted $want"; cat "$out"; fails=$((fails + 1)); return
  fi
  if [[ -n "$needle" ]]; then
    local posted
    posted="$(sed -n 's/^review_text_file=//p' "$gh_out")"
    if [[ "$needle" == "!"* ]]; then
      if [[ -n "$posted" ]] && grep -q -- "${needle#!}" "$posted"; then
        echo "FAIL $name: posted text still holds '${needle#!}'"; fails=$((fails + 1)); return
      fi
    elif [[ "$needle" == "+"* ]]; then
      grep -q -- "${needle#+}" "$posted" \
        || { echo "FAIL $name: posted text lost '${needle#+}'"; fails=$((fails + 1)); return; }
    elif [[ "$needle" == "kind="* ]]; then
      grep -q "failure_kind=${needle#kind=}" "$gh_out" \
        || { echo "FAIL $name: no failure_kind=${needle#kind=}"; fails=$((fails + 1)); return; }
    fi
  fi
  echo "OK   $name"
}

analysis="$(printf 'The change adds a check and its tests. %.0s' {1..20})"
bare=$'**Stopping Point**: Not a clean stopping point.\n\n### Verdict\n\n**Ready for merge.**'
full=$'## Review\n\n'"$analysis"$'\n\n**Stopping Point**: Clean stopping point reached.\n\n### Verdict\n\n**Ready for merge.**'

adjacent=$'## Review\n\n'"$analysis"$'\n\n**Stopping Point**: Clean stopping point reached.\n### Verdict\n\n**Ready for merge.**'

run_case adjacent-heading-kept 400 0 "$adjacent" '!Clean stopping point reached'
run_case adjacent-verdict-survives 400 0 "$adjacent" '+Ready for merge'
run_case verdict-only-fails-floor 400 1 "$bare" kind=too-short
run_case floor-off-by-default 0 0 "$bare"
run_case unset-floor-is-off "" 0 "$bare"
run_case analysis-passes-floor 400 0 "$full"
run_case stopping-point-removed 400 0 "$full" '!Stopping Point'
run_case analysis-kept-after-strip 400 0 "$full" '!Clean stopping point reached'

if (( fails > 0 )); then
  echo "::error::$fails review-floor case(s) failed"
  exit 1
fi
echo "All review-floor cases passed."
