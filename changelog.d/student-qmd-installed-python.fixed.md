- **`student-qmd` uses a runner's installed Python 3 under the default `python-version: 3.x`.**
  It skips `actions/setup-python` when `python3` 3.10 or later is already on the runner,
  since its scripts need only the standard library.
  A self-hosted runner on Debian 13, for which `setup-python` publishes no build,
  failed the step after the student-copy render had passed (Morrison-Lab/mlg#476).
  Any other `python-version` still sets that version up.
