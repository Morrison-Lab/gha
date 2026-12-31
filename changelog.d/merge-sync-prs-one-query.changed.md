- `merge-sync-prs.yml` reads 100 repositories in each GraphQL query.
  It made about 300 requests a run to read them all,
  so it now uses far less of the account's hourly request limit
  ([#3305](https://github.com/Morrison-Lab/gha/issues/3305)).
