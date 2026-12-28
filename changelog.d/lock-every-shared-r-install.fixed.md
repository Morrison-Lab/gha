- **More R installs on self-hosted runners no longer collide with those of another job.**
  The `R CMD INSTALL` steps of `lint-changed-lines`, `lint-changed-files`, `preview`, and `quarto-publish`,
  and the package install of `update-snapshots`, now wait for the same lock as the other installs.
  When the runner has R, `lint-changed-lines` installs a package's dependencies into a library of the job's own,
  as it already does on other runners.
  `scripts/with-r-install-lock.sh` keeps an old `00LOCK*` directory while an R install outside the lock is running,
  and skips the lock when R installs into a library that belongs to the job alone.
  Two installs inside other actions still run without the lock:
  `setup-r-dependencies` installs `pak`,
  and `setup-renv` installs `renv` when the runner lacks it
  ([gha#1424](https://github.com/Morrison-Lab/gha/issues/1424)).
