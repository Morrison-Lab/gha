#!/usr/bin/env bash
# Classify an opencode review run's outcome from its structured facts
# (gha#586): the CLI's exit code and the byte count of its stdout.
#
# Unlike classify-gemini-failure.sh, this script does not read raw error
# text -- opencode is invoked directly by our workflow, so its exit code
# and output size are already deterministic facts rather than prose that
# needs pattern-matching. The stderr text itself is rendered into the PR
# comment by report-opencode-run (truncated there), never embedded here,
# for the same reason classify-gemini-failure.sh keeps advice free of the
# raw error (gha#380 review finding 1).
#
# Usage: classify-opencode-run.sh <exit-code> <stdout-bytes> [<limited>]
#
# <exit-code> is empty when the run step stopped before it recorded one, as
# when the job reaches its time limit. That is a failed run (gha#2734),
# whatever <limited> says.
#
# <limited> is 'true' when the run step stopped at the account's usage limit
# with no other model to try; a free fallback may have ended at its own rate
# limit instead (gha#3421). A failed
# run with it set is `waived`, not `failed` (psw#908): the limit is the
# account's state, not a fault in the pull request or the workflow.
#
# Output contract, consumed by report-opencode-run by fixed line offset
# (the same four-part shape run-classify-gemini-failure-tests.sh pins):
#
#   kind=<review|failed|waived>
#   headline=<single line>
#   <blank line>
#   advice lines...
#
# The failure headline always begins "OpenCode review failed:" --
# classify-review-delivery.sh keys on that exact phrase to recognize a
# failed run as not-delivered, so rewording it here silently breaks the
# ai-code-review fallback loop. The waived headline begins "OpenCode review
# waived:", a marker of its own there, so a waived run is not-delivered too
# and the loop falls back to another reviewer.
set -euo pipefail

if [[ $# -lt 2 || $# -gt 3 ]]; then
  echo "usage: $0 <exit-code> <stdout-bytes> [<limited>]" >&2
  exit 2
fi

exit_code=$1
stdout_bytes=$2
limited=${3:-false}
if [[ "$limited" != true && "$limited" != false ]]; then
  echo "$0: <limited> must be 'true' or 'false', got '$limited'" >&2
  exit 2
fi
for value in "${exit_code:-0}" "$stdout_bytes"; do
  if [[ ! $value =~ ^[0-9]+$ ]]; then
    echo "$0: expected non-negative integers, got '$value'" >&2
    exit 2
  fi
done

if [[ -z "$exit_code" ]]; then
  echo 'kind=failed'
  echo 'headline=OpenCode review failed: the run stopped before the CLI finished.'
  echo
  cat <<'EOF'
The run step recorded no exit code, so the job was cancelled or reached its
time limit while the CLI was still running. Any output below is partial.
Check the job log, then re-run the review.
EOF
  exit 0
fi

if [[ "$exit_code" -eq 0 ]]; then
  if [[ "$stdout_bytes" -gt 0 ]]; then
    echo 'kind=review'
    echo 'headline=OpenCode review completed.'
    echo
    cat <<'EOF'
Post the review text verbatim; it is the agent's full output. A run that
completed with output is a delivered review even when it reports no findings.
EOF
    exit 0
  fi
  echo 'kind=failed'
  echo 'headline=OpenCode review failed: the agent exited successfully but produced no review.'
  echo
  cat <<'EOF'
Common causes: the model returned an empty response, or a prompt-addendum
instructed it to stay silent. Check the job log for the model's stderr,
re-run, and check https://opencode.ai/zen for service status before
treating this as a workflow bug.
EOF
  exit 0
fi

if [[ "$limited" == true ]]; then
  echo 'kind=waived'
  echo "headline=OpenCode review waived: the account's usage limit was reached."
  echo
  cat <<'EOF'
The OpenCode account's usage limit was reached, and no other model could
review (each was at a limit, rate-limited or not found), so no review ran. This says nothing about the pull request, so the check is
skipped rather than failed. Re-run the review after the limit resets, or get
the read from another reviewer.
EOF
  exit 0
fi

# The run step records 127 when the install left no CLI to run, and a shell gives
# the same code for a CLI that cannot start (gha#2985).
if [[ "$exit_code" -eq 127 ]]; then
  echo 'kind=failed'
  echo 'headline=OpenCode review failed: the OpenCode CLI could not be installed or started.'
  echo
  cat <<'EOF'
No review ran, and nothing here is about the pull request. The CLI is
downloaded at the start of each run, so this is most often a failed or slow
download. The job log has each try's error; re-run the failed jobs later.
EOF
  exit 0
fi

echo "kind=failed"
echo "headline=OpenCode review failed: the CLI exited ${exit_code} without completing the review."
echo
cat <<'EOF'
A non-zero exit means the run did not complete (auth rejection, quota or
credits exhausted, transport failure). Check the raw output below and the
job log; do not retry blindly against an auth or credits failure.
EOF
