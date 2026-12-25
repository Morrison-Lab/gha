- **`check-diff-scoped.sh` now runs `lint-qmd` on the `.qmd` files a branch
  changes** (#2882).
  CI's `lint-qmd` job fails a `.qmd` line past 80 columns, which the wrapper
  did not check, so an author learned of it only from CI.
  With no `.qmd` changed it passes at once.
  Otherwise it needs node and `npm install` in `lint-qmd/`, and reports itself
  unavailable without them.
