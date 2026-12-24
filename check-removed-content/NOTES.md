# Notes: `check-removed-content`

## Design

- `check-removed-content/` (Python, stdlib only) takes its git calls, flag reader, and path decoding from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  It keeps its own diff parser, because that also collects the removed lines with their old line numbers.
