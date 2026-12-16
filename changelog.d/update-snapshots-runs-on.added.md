- **`runs-on` input on `update-snapshots.yml`**, for both jobs.
  Empty keeps the default (`vars.CI_RUNNER` in a private repository,
  `ubuntu-latest` otherwise), so existing callers are unaffected.
  The workflow had no way to keep a private repository off `vars.CI_RUNNER`,
  so the bcs suite ran twice on the cf463 lab machines and timed out at
  60 minutes.
  The verification pass is also skipped when the first run changed no
  snapshot and failed no test, which halves the job when nothing changed.
