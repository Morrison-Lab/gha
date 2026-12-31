- `opencode-code-review.yml` now also prints the last lines of the OpenCode CLI's own log when it stops an attempt for using too much memory.
  They name the last model requests and tool calls, so the cause of the growth can be found (gha#3318).
