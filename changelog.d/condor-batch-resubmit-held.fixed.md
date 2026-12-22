- **`condor-batch` submits a job again after a cluster administrator held it**.
  A hold set with `condor_hold` by another user, such as "NFS changes (by user condor)",
  used to end the run with exit 70, so a required check went red for a reason outside the pull request.
  The script now waits `CONDOR_RESUBMIT_SECONDS` (default 60) and resubmits the same single job,
  at most `CONDOR_RESUBMITS` times (default 2, and 0 turns it off).
  A hold for the job's own fault, such as exceeding its disk request, still ends the run at once,
  and `wait-minutes` still counts from the first submission (gha#2300).
