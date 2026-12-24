# Notes: `check-formatting`

## Design

  `check-formatting/` wraps `posit-dev/setup-air` and
  `air format --check -- <path>`.
  It has no helper script: Air is a Rust binary, so there is no R
  session.
  Whole-tree (not diff-scoped): the check is check-only, and consumers
  opt in with their own reformat commit, so a first run going red on an
  unformatted tree is the intended adoption cost rather than
  pre-existing drift to tolerate.
