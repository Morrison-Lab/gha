- **This repository's own secret scan skips the `gh-pages` branch on pull requests and on `main`** (gha#3159).
  That branch held 12.69 of the 12.71 GB the scan read, so the `secrets` job took 6 to 12 minutes.
  `secrets-full-scan.yml` scans every branch once a week and files an issue when it does not pass.
  The `check-secrets` reference page shows how a site's caller can do the same.
