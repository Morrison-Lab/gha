- `claude-code-review.yml`: with `structured-verdict` on, the check for a review
  text that contradicts its checked verdict now reads the text the way later
  readers do, with the head SHA and no unreviewed-commit count.
  Such a failure is reported as `contradictory-verdict`, not `stub` (gha#3063).
