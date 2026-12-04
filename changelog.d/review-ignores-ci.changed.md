- `claude-code-review`: the reviewer judges the PR's content on its own terms and no longer reads CI state.
  The review step denies the `github_ci` MCP server, `gh pr checks`, `gh pr status`, `gh run`, and any command naming `statusCheckRollup`, `check-runs`, or `check-suites`,
  and the prompt forbids a CI section or a CI qualifier in the verdict,
  after a review of a clean diff wrote "Needs more work, only until the checks finish" (gha#2332).
