- `merge-sync-prs.yml` lists each sync pull request that is still held a day after it opened in one issue in gha,
  with the reason, and closes the issue when none is left.
  It leaves out one with the `hold-sync` label
  ([gha#3207](https://github.com/Morrison-Lab/gha/issues/3207)).
