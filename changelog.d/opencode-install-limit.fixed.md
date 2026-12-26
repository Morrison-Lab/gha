- `opencode-code-review.yml`: each try at installing the OpenCode CLI now has a time limit,
  so a download that hangs fails the review instead of ending the job as cancelled.
  The comment on the pull request names the install when the CLI could not be installed (gha#2985).
