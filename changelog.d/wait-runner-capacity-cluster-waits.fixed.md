- `scripts/wait-runner-capacity.sh` no longer counts a job that only waits for the
  cluster as a running job, so `WAIT_MAX_WORKERS` and `WAIT_GB_PER_JOB` stop
  holding other jobs on a host whose runners are mostly waiting (gha#1507).
