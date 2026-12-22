- `annotation-gate` allows the warning that `opencode-code-review.yml` prints when an attempt hangs, reaches a usage limit, or drops, and it tries again.
  The warning stayed on a run whose retry succeeded, and it blocked the pull request.
  A review that never succeeds still fails its own job (gha#2634).
