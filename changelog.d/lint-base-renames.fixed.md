- `lint-changed-lines` and `lint-changed-files`: a local run with `LINT_BASE` reads a renamed file as renamed,
  as a pull request does, so moving a file no longer reports every lint in it
  (Morrison-Lab/ai-config#7603).
