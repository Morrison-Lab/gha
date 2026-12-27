- **`open-sync-pr` adds its labels on the lab's self-hosted runners.**
  It used `gh pr edit`, which fails with the older `gh` there,
  so `bump-dev-version.yml` opened its pull request without the `pr-labels` label.
  It now calls the REST API.
