#!/usr/bin/env bash
# The "Plan the incremental render" step of preview/action.yml and
# quarto-publish/action.yml: lists the project's pages with `quarto inspect`,
# then runs the planner, which reads the rest from the environment.
set -euo pipefail
PROFILE_ARG=()
if [ -n "${RENDER_PROFILE:-}" ]; then
  PROFILE_ARG=(--profile "$RENDER_PROFILE")
fi
INSPECT_JSON="$RUNNER_TEMP/quarto-inspect.json"
export INSPECT_JSON
quarto inspect . "${PROFILE_ARG[@]}" > "$INSPECT_JSON" || echo '{}' > "$INSPECT_JSON"
PROJECT_DIR="$PWD" python3 "$(dirname "${BASH_SOURCE[0]}")/plan-incremental-render.py"
