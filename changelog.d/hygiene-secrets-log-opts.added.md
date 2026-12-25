- `check-repo-hygiene` takes a `secrets-log-opts` input, passed to `check-secrets`' `log-opts`, so a caller can narrow the commits the secret scan reads.
  The `bundle-repo-actions-tests` selftest job uses it to scan the last 200 commits, since a full scan took 560 of its 600 seconds and the `secrets` job already scans the whole history (#2896).
