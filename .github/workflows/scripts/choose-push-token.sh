#!/usr/bin/env bash
# Decide whether a sync pushes with WORKFLOW_TOKEN or with the built-in token.
#
# An org-level WORKFLOW_TOKEN is visible to every repository, but it may be
# expired or lack access to this one (gha#1807). So use it only if it can read
# this repository. That proves read access only, not push rights.
#
# A pull request pushed with the built-in token gets no checks until a person
# approves them. So a token that is only over GitHub's request limit does not
# fall back: the step fails, and the next sync does the work (gha#3272).
#
# Environment:
#   WORKFLOW_TOKEN   the secret, or empty when the caller has none
#   REPO             owner/name of the repository to push to
#   GITHUB_API_URL, GITHUB_OUTPUT   set by GitHub Actions
#   RETRY_DELAY      seconds between tries (default 15)
#
# Writes use-workflow-token=true or false to GITHUB_OUTPUT.
set -euo pipefail

if [ -z "${WORKFLOW_TOKEN:-}" ]; then
  echo "use-workflow-token=false" >> "$GITHUB_OUTPUT"
  exit 0
fi

answer=$(mktemp)
trap 'rm -f "$answer"' EXIT

# Retry first, since a short refusal can pass in seconds. The header comes from
# standard input, so the token is not in the list of running processes.
# Judge by the HTTP status: when GitHub asks for a wait longer than
# --retry-max-time, some versions of curl give up and still exit 0.
status=$(curl -sS --fail-with-body --retry 4 --retry-delay "${RETRY_DELAY:-15}" \
  --retry-max-time 300 --retry-all-errors -o "$answer" -w '%{http_code}' -H @- \
  "${GITHUB_API_URL}/repos/${REPO}" <<< "Authorization: Bearer ${WORKFLOW_TOKEN}") || true

# A renamed repository answers with a redirect, and git follows it.
if [[ "$status" == [23]?? ]]; then
  echo "use-workflow-token=true" >> "$GITHUB_OUTPUT"
  exit 0
fi

# GitHub sends its reason as JSON. Any other answer has no reason to print.
reason=$(jq -r '.message | strings | gsub("[\r\n]+"; " ")' "$answer" 2> /dev/null) || reason=''
reason=${reason:-no reason given}

if [[ "$reason" == *"rate limit"* ]]; then
  echo "::error::WORKFLOW_TOKEN is over GitHub's request limit, so this sync stopped before it changed anything. Run it again in an hour. GitHub's answer: ${reason}"
  exit 1
fi

echo "::warning::WORKFLOW_TOKEN cannot read ${REPO}; falling back to the built-in github.token. GitHub's answer: ${reason}"
echo "use-workflow-token=false" >> "$GITHUB_OUTPUT"
