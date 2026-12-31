- `scripts/run-runner-exclusive.sh` now sets a runner's missing job hooks before it starts the listener.
  A runner set up without `register-self-hosted-runner.sh` had none,
  so its jobs skipped the disk check and the cleanup,
  and `actions/setup-python` failed there on Debian 13
  ([#1205](https://github.com/Morrison-Lab/gha/issues/1205)).
