- **Sync pull requests in Morrison-Lab sites merge by themselves**.
  A scheduled job here merges the pull request that `sync-shared-fragments.yml` opens on `automated/sync-site-scaffolding`,
  once every check on it and its review pass.
  It leaves one alone when a person has added a commit, when it changes a file outside its manifest,
  or when it carries the `hold-sync` label
  ([gha#3009](https://github.com/Morrison-Lab/gha/issues/3009)).
