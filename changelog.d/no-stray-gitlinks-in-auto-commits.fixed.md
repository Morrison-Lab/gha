- `claude.yml`, `gemini.yml`, `sync-upstream.yml`, and `open-sync-pr` no longer commit a repository
  that a dropped submodule left in the working tree.
  A leftover repository with no commit also made the automatic commit fail
  ([#2618](https://github.com/Morrison-Lab/gha/issues/2618)).
