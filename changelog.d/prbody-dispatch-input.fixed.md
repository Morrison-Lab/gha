- `check-common/prbody.py` finds the pull request from a dispatched run's `pr_number` input,
  so a check that reads the description or labels also works in a run that `pr-ci-watchdog.yml` started.
