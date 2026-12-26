- `test-coverage`: a private repository that passes no `CODECOV_TOKEN` gets a warning that Codecov
  refuses the upload (gha#2971).
  Before, a pull request's job was green with nothing uploaded, and the default branch failed after the merge.
