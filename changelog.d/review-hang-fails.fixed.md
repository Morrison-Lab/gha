- **A review that hangs until the job timeout now fails `require-review`
  instead of skipping it** (#2873).
  A job stopped by its own `timeout-minutes` ends `cancelled`, the result a
  superseded run gets, so `require-review` skipped gray and the PR was left
  with no review and no red check.
  In `claude-code-review.yml`, each attempt now runs under a step timeout
  that ends 5 minutes before the job's, and the retry starts only with at
  least 3 minutes left.
  A step timeout ends the step `failure`, so the review job fails and
  `require-review` goes red.
  In `opencode-code-review.yml`, the attempt loop stops before the job's
  30 minutes, with 4 minutes left for posting, and an attempt runs for at
  most the time that is left.
