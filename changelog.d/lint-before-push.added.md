- `lint-changed-lines` and `lint-changed-files`: set `LINT_BASE` to a git revision to run either script before a push, when no pull request exists.
  The changed files and lines then come from git, and the scripts need no token (ai-config#4760).
