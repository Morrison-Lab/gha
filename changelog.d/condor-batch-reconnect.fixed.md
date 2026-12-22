- **`condor-batch` now waits out a reboot of the cluster head**.
  When the connection drops while a job is queued or running, the script tries the head again
  for up to `CONDOR_RECONNECT_MINUTES` (default 15, and 0 turns it off),
  then goes on waiting for the same job instead of ending the run (gha#2301).
  It never submits a second job, and `CONDOR_WAIT_MINUTES` keeps counting through the outage.
  A head that goes down without closing the connection is noticed after about 5 minutes.
