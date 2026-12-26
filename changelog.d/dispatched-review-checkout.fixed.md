- `gemini-code-review` and `antigravity-code-review`: a review started by hand checks out the pull request's head.
  It read the branch the run started on, usually the default one,
  so the pull request's new files looked missing (gha#2835).
  A fork's pull request with the `safe-to-test` label still reads the branch the run started on.
