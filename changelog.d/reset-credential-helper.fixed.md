- A deploy by `altdoc-multiversion-docs.yml` no longer fails after a push that landed,
  on a self-hosted runner whose git credential cache has a stale socket.
  The other gh-pages workflows already reset the helper.
  Git commands that take a token in a URL no longer hand that token to the runner user's credential helper,
  which other jobs on the runner share:
  `claude.yml`, `gemini.yml`, `sync-upstream.yml`, `check-term-links.yml`, `check-source-overlap`,
  `checkout-submodules`, and `checkout-reference-repos`.
  The new `audit_credential_helper.py` fails this repository's selftest when a step skips the reset (gha#2019).
