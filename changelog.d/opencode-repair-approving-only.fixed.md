- **A broken verdict copy is repaired only in an OpenCode review that approves** (gha#3354):
  `report-opencode-run` leaves the review as it is when a verdict in its text or in another `review-data` block does not approve,
  because the merge gate credits a readable block over the text.
