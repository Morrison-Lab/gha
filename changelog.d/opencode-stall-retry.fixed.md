- `opencode-code-review.yml` now kills an OpenCode attempt that hangs with no review text and only the session banner on stderr,
  after `opencode-stall-seconds` (default `'300'`), and retries it within `opencode-attempts`,
  instead of letting it run to the 1500-second timeout and fail unretried.
  The new `opencode-fallback-model` input names a model for the attempts after a hung one (gha#2573).
