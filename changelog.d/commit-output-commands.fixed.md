- `claude.yml`, `gemini.yml`, `sync-upstream.yml`, `update-snapshots.yml`, `cleanup-pr-previews.yml`, `preview-deploy.yml`,
  and `open-sync-pr` can no longer run a workflow command from the name of a file
  that git prints while they stage, commit, or merge it (gha#2945).
