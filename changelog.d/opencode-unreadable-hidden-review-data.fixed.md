- **An approving OpenCode review is no longer refused when only its hidden verdict copy is broken** (gha#3349):
  `report-opencode-run` replaces an unreadable `review-data` comment with the visible `json` copy that follows it,
  when the two differ only in commas and spacing.
