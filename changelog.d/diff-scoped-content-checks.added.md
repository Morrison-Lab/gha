- **`check-diff-scoped.sh` runs the content checks that CI runs on a gha pull request** (#3440).
  `content-checks/run-caller-checks.py` now also reads the selftest steps that check the pull request's own diff, over 100 of them, so a new check joins the pre-push run by itself.
