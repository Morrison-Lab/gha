- `check-links` no longer fails a pull request on a link that it does not add when the link's host sends a wrong or expired certificate.
  The link gets a warning, which `annotation-gate` allows.
  A link that the pull request adds still fails, as does a run that is not on a pull request (#3460).
