- **A runner whose registration GitHub deleted no longer restarts in a loop** --
  `scripts/run-runner-exclusive.sh` exits 78 when the listener's log of that run says so,
  and the unit keeps that failed instead of restarting it.
  The header of `scripts/register-self-hosted-runner.sh` has the steps to register the runner again
  ([#2774](https://github.com/Morrison-Lab/gha/issues/2774)).
