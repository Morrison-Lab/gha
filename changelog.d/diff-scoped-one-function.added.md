- **`check-diff-scoped.sh` now runs the one-function-per-file rule**,
  so a second function in a changed file fails before the push instead of in CI
  (missed on gha#2602).
