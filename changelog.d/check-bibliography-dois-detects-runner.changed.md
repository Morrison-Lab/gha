- `check-bibliography-dois.yml` skips the R setup steps by itself on a self-hosted runner,
  so a private repository that sets `CI_RUNNER` no longer has to pass `preinstalled-toolchain` (gha#1901).
  A self-hosted runner now needs R with pak installed.
