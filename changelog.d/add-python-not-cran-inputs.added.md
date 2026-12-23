- **`setup-python`, `python-version`, and `not-cran` inputs on `r-cmd-check.yml` and `test-coverage.yml`**,
  all defaulting to off (Python `3.12`), so existing callers are unaffected.
  Packages that use `reticulate` can now install Python, and tests guarded by
  `testthat::skip_on_cran()` can run, without a bespoke workflow
  ([gha#2701](https://github.com/Morrison-Lab/gha/issues/2701)).
