- **A package that is replaced while another job uses it no longer blocks R installs on self-hosted runners.**
  Jobs that share an R library no longer replace each other's `jsonlite`:
  `check-bibliography-dois` holds back the same package versions as the site builds.
  The lint and `update-snapshots` jobs no longer upgrade the installed dependencies of a package.
  When a package is replaced while in use on a network drive,
  `scripts/with-r-install-lock.sh` moves the folder left behind out of the way and runs the install once more
  ([gha#2807](https://github.com/Morrison-Lab/gha/issues/2807)).
