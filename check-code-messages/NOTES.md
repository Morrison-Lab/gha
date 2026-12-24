# Notes: `check-code-messages`

## Design

- `check-code-messages/` (Python, stdlib only) keeps R's printed diagnostics out of rendered code.
  It lints calls known to print a message, and it scans a rendered site for stderr output blocks.
  It takes its git calls and diff parser from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  It passes over a call that moved together with the run of non-blank code lines around it, since `geom_smooth() +` reads the same in every plot.
