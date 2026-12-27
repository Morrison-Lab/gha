- `check-removed-content` also fails when a pull request removes an id,
  a top-level R, Python, or Julia function,
  or a code file that nothing in the repository replaces,
  unless the pull request body names it.
  The new inputs `ids`, `code`, and `code-globs` control it (gha#1211).
