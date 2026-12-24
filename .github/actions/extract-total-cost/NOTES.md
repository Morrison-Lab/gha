# Notes: `.github/actions/extract-total-cost`

## Design

- `.github/actions/extract-total-cost/` -- wraps
  `scripts/extract-total-cost.sh`, which extracts `total_cost_usd` from a
  claude-code-action execution-output file's last `result` event. `claude.yml`
  calls it once, right after "Run Claude Code", and both its
  comment-posting steps ("Post Claude's response if no code was committed"
  and "Finalize PR for issue trigger") read the shared
  `steps.cost.outputs.cost` -- a single extraction instead of duplicating the
  jq filter at both call sites (gha#219 review finding 1).
