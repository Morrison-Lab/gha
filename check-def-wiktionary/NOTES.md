# Notes: `check-def-wiktionary`

## Design

- `check-def-wiktionary/` (Python, stdlib only) takes its git calls and diff parser from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  Its Wikipedia query follows redirects, so a lookup answers with the target's title for a redirect, and `same_topic` decides whether to flag it (gha#2389).
