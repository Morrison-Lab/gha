- `sync-shared-fragments.yml` and `sync-upstream.yml` now fail with a clear message
  when `WORKFLOW_TOKEN` is over GitHub's request limit.
  Before, they fell back to the built-in token,
  and the sync pull request got no checks until a person approved them (gha#3272).
  The warning about any other refusal now shows GitHub's reason.
