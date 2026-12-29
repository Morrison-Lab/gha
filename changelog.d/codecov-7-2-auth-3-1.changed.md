- `test-coverage` now uses codecov/codecov-action v7.2.0, up from v7.1.1, and
  `antigravity-review` uses google-github-actions/auth v3.1.0, up from v3.0.0
  (gha#3135).
  The Codecov action now passes its name and version to the Codecov CLI.
  The auth action now retries a failed token exchange.
