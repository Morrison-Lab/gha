- `content-checks`:
  add a composite action and reusable workflow that run every diff-scoped content check
  in this repository from one job (gha#1848).
  The runner finds the checks from their `action.yml` files,
  so a check merged here runs in each caller after the next tag slide,
  with no caller workflow of its own.
  A check is bundled when its action declares `base-ref`,
  runs one `python3 "$GITHUB_ACTION_PATH/<script>.py"` step after an optional Python setup,
  and sets its environment only from its own inputs.
  A caller's `.github/content-checks.yml` turns checks off and sets their inputs;
  an unknown check or input in it is an error.
