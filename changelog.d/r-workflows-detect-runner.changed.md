- `spellcheck.yml`, `lint-changed-files.yml`, and `version-check.yml` skip the R setup steps by themselves
  on a self-hosted runner, as `check-bibliography-dois.yml` does,
  so a private repository that sets `CI_RUNNER` no longer has to pass `preinstalled-toolchain` (gha#2627).
  A self-hosted runner now needs R for these workflows, with pak for the first two.
