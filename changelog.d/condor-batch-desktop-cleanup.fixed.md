- **`condor-batch` removes desktop-pool run directories, sweeps old ones on every job, and removes jobs a cancelled run left behind**.
  On a desktop-pool head the run root is relative to the login home,
  and the cleanup changed to `/` before removing it, so it removed nothing
  and `~/lds-ci` on csci-lab-head grew to 3.6 TB.
  The cleanup now resolves the directory before it leaves it.
  Before every submit, the job also removes the head's own other run directories
  older than `STALE_MINUTES` (at least 15) whose job is no longer queued,
  not only after a failed copy,
  and runs `condor_rm` on a job still queued from a directory older than
  `CONDOR_ORPHAN_HOURS` (default 24, 0 for never).
  Each run records its head, because cse-head and csci-head share a run root
  and each schedd sees only its own queue;
  a job counts as queued only when its log is that directory's,
  read from one queue listing per sweep.
  Another head's run is removed when it never submitted a job,
  or once it is older than twice `CONDOR_ORPHAN_HOURS`, without `condor_rm`,
  so its own head removes the job first.
  Removed directories are renamed and deleted by one background process
  at a time, so a large backlog does not delay the job.
  The cancel cleanup also checks the job's log before `condor_rm`,
  and keeps the run's record when the queue cannot be read.
  A run whose `condor_wait` failed now removes its job before it exits 70.
  The action's new `always()` step removes any cluster job the run recorded
  and did not see end, because a cancelled run could kill the script before its
  signal trap ran, and lds run 46187524096 left job 28183 running for two days.
- **`condor-batch` sizes the disk request to the checkout**.
  A fixed 20GB request held jobs with "Job has exceeded allocated disk"
  once the checkout tarball reached 8.6 GB.
  The request now covers the tarball, the unpacked checkout, any transferred
  image, and `CONDOR_DISK_HEADROOM` (default 10GB), with `REQUEST_DISK` as the floor.
  The job deletes the tarball once it has unpacked it,
  a held job is removed (`periodic_remove`) so the run ends with exit 70 and the
  tail of `condor.log` instead of waiting forever,
  and the log reports the tarball's size and how much of it is `.git`.
  A new `exclude` input sets `RSYNC_EXCLUDE`.
- **`condor-batch` logs each job's resource use against its request**.
  When the job ends, the log prints the CPUs, memory, and disk it used,
  requested, and was allocated, from `condor.log`,
  so a job that uses more CPUs than it requests shows in the run's log.
