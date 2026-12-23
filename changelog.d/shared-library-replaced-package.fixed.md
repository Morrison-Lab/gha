- **A package that is replaced while another job uses it no longer blocks R installs on self-hosted runners.**
  `check-bibliography-dois` now holds back the same package versions as `preview` and `quarto-publish`,
  and `lint-changed-files`, `lint-changed-lines` and `update-snapshots` no longer upgrade the installed dependencies of a package,
  so jobs that share an R library stop replacing each other's `jsonlite`.
  When a package is replaced while in use on a network drive,
  `scripts/with-r-install-lock.sh` moves the folder left behind out of the way and runs the install once more
  ([gha#2807](https://github.com/Morrison-Lab/gha/issues/2807)).
