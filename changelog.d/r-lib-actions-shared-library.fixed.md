- **The two R package installs inside `r-lib/actions` no longer write to a
  shared library unlocked** (#3110).
  `scripts/use-job-r-library.sh` now also sets `R_LIB_FOR_PAK` to the job's
  own library.
  Before, `setup-r-dependencies` installed `pak` into the runner's site
  library on a runner that already has R.
  `lint-changed-files`, `lint-changed-lines`, `preview`, and `quarto-publish`
  install `renv` under `scripts/with-r-install-lock.sh` before `setup-renv`
  runs, so `setup-renv` finds it and skips its own unlocked install.
