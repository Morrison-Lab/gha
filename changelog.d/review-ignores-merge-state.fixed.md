- `claude-code-review`: the reviewer can no longer read `gh pr view`'s `mergeStateStatus` or `mergeable` fields, and the prompt says a NOT_CLEAN verdict lists its reasons in `findings`.
  A reviewer that read an `UNSTABLE` state caused by the previous round's failed `require-clean-verdict` check returned NOT_CLEAN with no findings on every round, so a clean diff could never pass (gha#2348).
