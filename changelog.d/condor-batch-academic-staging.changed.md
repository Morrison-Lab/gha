- `condor-batch` stages a desktop-pool run in `/academic/dem-courses/lds-ci`,
  which every csci-lab machine mounts, instead of `~/lds-ci` in the NFS login home (gha#2247).
  The checkout is still packed on the runner's local disk.
  Only the tarball, the steps file, and the image are copied to the head.
  `CONDOR_DESKTOP_ROOT` still sets the directory, and a relative path is still under the login home.
  The head's account must own that directory, and the run is not staged there otherwise.
- Every desktop job also sweeps the old `~/lds-ci` (`CONDOR_DESKTOP_OLD_ROOT`),
  so the runs left there are removed,
  and a job still queued from one past `CONDOR_ORPHAN_HOURS` is removed with `condor_rm`.
- On every head, the staged copies are owner-only, and so are the run directory and the files the job writes there.
  The run directory's mode is set outright, since a default ACL on a shared directory would override the umask.
  On a desktop head the root is set to owner-only too.
