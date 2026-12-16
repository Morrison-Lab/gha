- **`condor-batch` streams the job's output while it runs**
  ([Morrison-Lab/mlg#488](https://github.com/Morrison-Lab/mlg/issues/488)).
  The submit file now sets `stream_output` and `stream_error`.
  Before, stdout and stderr came back only when the job exited.
  So a job removed at the `wait-minutes` limit printed nothing,
  and no log of where it stalled was left anywhere.
  The `wait-minutes` description now says the limit counts from submission,
  and that the step fails instead of falling back when `allow-local-fallback` is `'false'`.
