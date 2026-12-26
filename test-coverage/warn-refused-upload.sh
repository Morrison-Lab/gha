#!/usr/bin/env bash
# Warn before an upload that Codecov always refuses: from a private
# repository with no token ("Token required - not valid tokenless upload").
# With fail-ci-if-error off, as on a pull request by default, the job is
# green anyway, and only the default branch turns red after the merge (gha#2971).
set -euo pipefail

if [ "${REPO_PRIVATE:-}" = "true" ] && [ -z "${CODECOV_TOKEN:-}" ]; then
  echo "::warning title=Coverage not uploaded::Codecov refuses an upload from a private repository without a token, so this run uploads nothing. Add the CODECOV_TOKEN secret, and pass it to this workflow."
fi
