- `opencode-code-review.yml` now writes the PR diff and the changed-file list
into `.opencode-review-input/` in the workspace instead of `/tmp`, so the
agent can page a long diff (gha#2563).
OpenCode auto-rejects reads outside its project directory, so on a diff longer
than one read the agent gave up and the run reported "the agent exited
successfully but produced no review".
