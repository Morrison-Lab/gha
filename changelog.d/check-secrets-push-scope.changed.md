- The reusable `check-secrets.yml` now scans only the pushed commits on a
  `push` event, through the new `push-scope-pushed-commits` input (default
  `true`).
  The full-history scan on every push to main passed its 20-minute timeout on
  a loaded runner (Morrison-Lab/gha#2290).
  The weekly schedule, manual runs, a new branch, a force push, and a caller
  that sets `log-opts` still scan the full history.
