- `sync-shared-fragments.yml` and `sync-upstream.yml` retry the check of `WORKFLOW_TOKEN` for a minute
  before they fall back to the built-in token.
  One short refusal by GitHub no longer leaves a sync pull request with no checks.
