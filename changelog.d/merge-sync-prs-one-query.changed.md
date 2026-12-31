- `merge-sync-prs.yml` reads all repositories in two GraphQL queries instead of about 300 requests,
  so it uses far less of the account's hourly request limit
  ([#3305](https://github.com/Morrison-Lab/gha/issues/3305)).
