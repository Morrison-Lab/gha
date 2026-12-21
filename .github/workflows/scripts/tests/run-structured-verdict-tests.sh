#!/usr/bin/env bash
# Offline checks for the structured-verdict schema (gha#2494).
#
# run-claude-review-attempt passes review-verdict.schema.json to the Claude
# Code CLI as `--json-schema '<schema>'`, single-quoted inside claude_args.
# These checks pin what that relies on:
#   1. the file is valid JSON;
#   2. it holds no single quote, which would end the quoted argument early;
#   3. its required keys are exactly the keys of the review-data template in
#      the prompt, so the appended payload and the prose payload describe the
#      same record and the classifier reads both the same way;
#   4. its verdict enum is the set the classifier's payload path accepts.
set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
root="$(cd "$here/../../../.." && pwd)"
schema="$root/.github/actions/run-claude-review-attempt/review-verdict.schema.json"
action="$root/.github/actions/run-claude-review-attempt/action.yml"
failures=0
ran=0
fail() { echo "::error::$1"; failures=$((failures + 1)); }

ran=$((ran + 1))
jq -e . "$schema" > /dev/null || fail "schema is not valid JSON"

ran=$((ran + 1))
if grep -q "'" "$schema"; then
  fail "schema holds a single quote, which ends the --json-schema argument early"
fi

# The hidden review-data comment in the prompt: the lines from the
# `<!-- review-data:` marker to the closing `-->`. Its keys are the first
# quoted word on each `"key":` line.
template_keys="$(
  awk '/^ *<!-- review-data:/ {on=1; next} on && /^ *-->/ {exit} on' "$action" \
    | sed -n 's/^ *"\([a-z_]*\)":.*/\1/p' | sort
)"
schema_keys="$(jq -r '.required[]' "$schema" | sort)"
ran=$((ran + 1))
if [[ -z "$template_keys" ]]; then
  fail "found no review-data template in $action"
elif [[ "$template_keys" != "$schema_keys" ]]; then
  fail "schema required keys differ from the prompt template: template=[$(echo $template_keys)] schema=[$(echo $schema_keys)]"
fi

# The accepted set is read from the classifier's payload branches
# (`payload_verdict == "X"`), not typed here, so a verdict the classifier
# gains or drops turns this check red.
classifier="$root/.github/workflows/scripts/classify-review-verdict.sh"
accepted="$(sed -n 's/.*payload_verdict == "\([A-Z_]*\)".*/\1/p' "$classifier" | sort -u | paste -sd' ' -)"
verdicts="$(jq -r '.properties.verdict.enum | sort | join(" ")' "$schema")"
ran=$((ran + 1))
if [[ -z "$accepted" ]]; then
  fail "found no payload_verdict branches in $classifier"
elif [[ "$verdicts" != "$accepted" ]]; then
  fail "verdict enum is [$verdicts], the classifier accepts [$accepted]"
fi

if (( failures > 0 )); then
  echo "::error::$failures structured-verdict check(s) failed"
  exit 1
fi
echo "structured-verdict schema: $ran checks passed"
