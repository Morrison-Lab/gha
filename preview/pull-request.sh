#!/usr/bin/env bash
# check-one-function-per-file: allow-multiple
# Write the facts about the pull request being built as step outputs:
# `number`, `head-sha`, `base-ref`, `base-sha`, and `labels` (a JSON array of
# names). Later steps of the action read them from here and never from
# `github.event.pull_request`, which a `workflow_dispatch` run does not have.
#
# With PR_NUMBER empty, the facts are the event's own, passed in EVENT_*.
# With PR_NUMBER set (gha#2987), they come from GitHub's API, and the run must
# be on that pull request's own branch in this repository. Otherwise the build
# would render one branch and call it another pull request's preview.
set -euo pipefail

write_outputs() {
  {
    echo "number=$1"
    echo "head-sha=$2"
    echo "base-ref=$3"
    echo "base-sha=$4"
    echo "labels<<__PR_LABELS__"
    echo "$5"
    echo "__PR_LABELS__"
  } >> "$GITHUB_OUTPUT"
}

if [ -z "${PR_NUMBER:-}" ]; then
  write_outputs "${EVENT_NUMBER:-}" "${EVENT_HEAD_SHA:-}" "${EVENT_BASE_REF:-}" \
    "${EVENT_BASE_SHA:-}" "${EVENT_LABELS:-[]}"
  exit 0
fi

case "$PR_NUMBER" in
  *[!0-9]*)
    echo "::error::pr_number must be a pull request number, not '$PR_NUMBER'."
    exit 1
    ;;
esac
if ! pr=$(gh api "repos/${GITHUB_REPOSITORY}/pulls/${PR_NUMBER}" --jq '{
  number, state, head_repo: (.head.repo.full_name // ""), head_ref: .head.ref,
  head_sha: .head.sha, base_ref: .base.ref, base_sha: .base.sha,
  labels: [.labels[].name]}'); then
  echo "::error::Could not read pull request ${PR_NUMBER}. In a private repository a preview cannot be started by hand, because this job's token cannot read pull requests."
  exit 1
fi
field() { jq -r ".$1" <<< "$pr"; }
if [ "$(field state)" != "open" ]; then
  echo "::error::Pull request ${PR_NUMBER} is not open, so it gets no preview."
  exit 1
fi
if [ "$(field head_repo)" != "$GITHUB_REPOSITORY" ] || [ "refs/heads/$(field head_ref)" != "$GITHUB_REF" ]; then
  echo "::error::This run is on ${GITHUB_REF}, which is not the branch of pull request ${PR_NUMBER}. Start the workflow on that pull request's branch."
  exit 1
fi
write_outputs "$(field number)" "$(field head_sha)" "$(field base_ref)" \
  "$(field base_sha)" "$(jq -c .labels <<< "$pr")"
