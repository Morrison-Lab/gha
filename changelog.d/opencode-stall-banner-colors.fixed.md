- `opencode-code-review.yml` now detects a hung OpenCode run when the CLI wraps its session banner in color codes.
  The stall check counted the two color-only lines as output,
  so a hung run was never retried and ran for the full 25 minutes (gha#2634).
