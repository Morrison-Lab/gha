- **`check-python-files`** (new).
  Lints the lines that a pull request adds to Python files,
  with the lab's Ruff configuration or the repository's own `ruff.toml`
  (gha#3279).
  It passes over files that a sync workflow copied in,
  and gives scripts that a page runs the shorter list of rules for chunks.
  The content-checks bundle runs it, so a site that calls the bundle gets it with no change.
