- **`test-tools`**
  ([#3075](https://github.com/Morrison-Lab/gha/issues/3075)):
  add a composite action and reusable workflow
  that run a repository's self-tests for its own scripts and filters.
  It runs every file that matches `tools/tests/test_*.py`,
  fails when one fails or when none is found,
  and can install Python packages and Quarto first.
