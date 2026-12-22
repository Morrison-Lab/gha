- `content-checks`: a `paths-ignore` under the config's `defaults:` now adds to a check's own ignore list instead of replacing it,
  so `check-one-function-per-file` keeps skipping `.github` and `tests`.
  A YAML list as a config value is now an error;
  before, its Python form reached the checks as garbled patterns.
