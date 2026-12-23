- `scripts/check-runner-work-folder.sh` fails when a self-hosted runner's work folder is under the home directory,
  which is a slow network disk on the lab hosts (gha#2325).
  The registration script runs it before it configures or starts a runner,
  and the job-started hook runs it for each job.
  Set `RUNNER_ALLOW_HOME_WORK=1` in the runner's `.env` file where the home is a local disk.
