- **The selftest runs again**
  ([#1863](https://github.com/Morrison-Lab/gha/issues/1863)):
  `_selftest.yml` had passed GitHub's 500 KB workflow file limit,
  so no run of it started on any pull request.
  The content checks' jobs moved to `_selftest-content-checks.yml` and `_selftest-content-checks-2.yml`,
  which have the same triggers
  ([#2900](https://github.com/Morrison-Lab/gha/issues/2900)).
