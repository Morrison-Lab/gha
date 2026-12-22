#!/usr/bin/env bash
# Tests for quote-crossrefs.py, and for its inline copy in
# claude-code-review.yml's "Post review comment" step (gha#2656).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)"
SCRIPT="$ROOT/.github/workflows/scripts/quote-crossrefs.py"
WORKFLOW="$ROOT/.github/workflows/claude-code-review.yml"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
fails=0

marked() { sed -n '/# crossref-quoting begin/,/# crossref-quoting end/p' "$1"; }
marked "$SCRIPT" > "$TMP/script.py"
marked "$WORKFLOW" | sed -E 's/^ {10}//' > "$TMP/inline.py"
if ! grep -q 'KIND = ' "$TMP/inline.py"; then
  echo "::error::could not extract the crossref-quoting block from $WORKFLOW"
  exit 1
fi
if ! diff "$TMP/script.py" "$TMP/inline.py"; then
  echo "::error::the copy in claude-code-review.yml differs from quote-crossrefs.py"
  fails=$((fails + 1))
fi

# The shell lines of the step, from the heredoc to the reassignment of REVIEW.
sed -n '/^ *QUOTE_PY=/,/^ *REVIEW="${QUOTED:-/p' "$WORKFLOW" | sed -E 's/^ {10}//' > "$TMP/step.sh"

run_case() {
  local name="$1" input="$2" expect="$3" got
  # `bash -e`, as the runner runs a `run:` step with no `shell:` key.
  got="$(REVIEW="$input" bash -e -c 'source "$1"; printf "%s" "$REVIEW"' _ "$TMP/step.sh")" || got="exit $?"
  if [ "$got" = "$expect" ]; then
    echo "ok   $name"
  else
    echo "::error::$name: expected [$expect], got [$got]"
    fails=$((fails + 1))
  fi
}

run_case "a cross-site reference is quoted" \
  'reads "@mcs:thm-append-length gives" now' 'reads "`@mcs:thm-append-length` gives" now'
run_case "a reference on the same site is quoted" 'see @thm-append-length.' 'see `@thm-append-length`.'
run_case "a bare site name is quoted" 'link @mds, then @pds' 'link `@mds`, then `@pds`'
run_case "a reference in link text is quoted" '[@mcs:def-list](https://x.org)' '[`@mcs:def-list`](https://x.org)'
run_case "a code span is left alone" 'the `@mcs:def-list` id' 'the `@mcs:def-list` id'
run_case "a double-backtick span is left alone" '``a ` @mcs:def-list``' '``a ` @mcs:def-list``'
fenced=$'x\n```json\n{"m": "@mcs:def-list"}\n```\nsee @def-list'
run_case "a fenced block is left alone, the text after it is not" \
  "$fenced" $'x\n```json\n{"m": "@mcs:def-list"}\n```\nsee `@def-list`'
run_case "a hidden review-data comment is left alone" \
  $'<!-- review-data:\n{"m": "@mcs:def-list"}\n-->' $'<!-- review-data:\n{"m": "@mcs:def-list"}\n-->'
run_case "a real mention is left alone" '@claude review, cc @d-morrison' '@claude review, cc @d-morrison'
run_case "a longer username is left alone" 'thanks @mcsmith and @mcs-dev' 'thanks @mcsmith and @mcs-dev'
run_case "an address and a path are left alone" 'me@mcs.edu x/@mcs' 'me@mcs.edu x/@mcs'
run_case "text with no reference is unchanged" 'No blocking issues.' 'No blocking issues.'

# A rewrite that fails posts the review unchanged.
mkdir "$TMP/bin"
printf '#!/usr/bin/env bash\nexit 1\n' > "$TMP/bin/python3"
chmod +x "$TMP/bin/python3"
PATH="$TMP/bin:$PATH" run_case "a failed rewrite keeps the review" 'see @thm-x' 'see @thm-x'

if [ "$fails" -gt 0 ]; then
  echo "::error::$fails crossref-quoting case(s) failed"
  exit 1
fi
echo "All crossref-quoting cases passed."
