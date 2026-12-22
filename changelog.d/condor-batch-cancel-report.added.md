- **`condor-batch` says what a cancelled job was doing before it deletes the job's run directory** (gha#2487).
  A run that was cancelled, that hit its `timeout-minutes`, or whose connection to the cluster head dropped deleted the directory without printing anything from it,
  so nobody could tell whether the job had sat in the queue or run slowly.
  It now prints the job's state in the queue, the event lines of `condor.log`, and the last 50 lines each of the job's stdout and stderr.
