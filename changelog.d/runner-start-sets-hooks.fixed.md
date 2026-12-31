- `scripts/run-runner-exclusive.sh` now sets a runner's missing job hooks before it starts the listener.
  Before, only `register-self-hosted-runner.sh` set them.
  One runner had none, so its jobs skipped the disk check and the cleanup,
  and `actions/setup-python` failed there on Debian 13
  ([#1205](https://github.com/Morrison-Lab/gha/issues/1205)).
  A runner that gains the job-started hook this way fails its jobs
  when its work folder is under the home directory,
  unless its `.env` sets `RUNNER_ALLOW_HOME_WORK=1`
  ([#2325](https://github.com/Morrison-Lab/gha/issues/2325)).
