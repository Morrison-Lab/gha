- `check-merge-drops` no longer reports a line that the kept side had already removed in its own history.
  This happens when a stacked PR merges its base branch after the PR below it was squash-merged:
  the upper branch already held the lower PR's line and rewrote it,
  so keeping the upper branch's version supersedes the line rather than losing it
  (Morrison-Lab/lds#3828).
  A line the kept side never held is still reported.
