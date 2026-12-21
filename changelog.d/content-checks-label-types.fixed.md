- `examples/content-checks.yml` now runs on `labeled` and `unlabeled` too,
  so adding `size-exempt` or `mixed-ok` after a pull request opens runs the checks again with the label.
  Before, the label had no effect until the next push, since "Re-run all jobs" replays the old payload (#2524).
  Callers copied from the stub need the same `types:` line.
