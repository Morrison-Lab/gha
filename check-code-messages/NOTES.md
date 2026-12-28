# Notes: `check-code-messages`

## Design

- `check-code-messages/` (Python, stdlib only) keeps R's printed diagnostics out of rendered code.
  It lints calls known to print a message, and it scans a rendered site for stderr output blocks.
  It takes its git calls and diff parser from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside it.
  It passes over a call that moved together with the run of non-blank code lines around it, since `geom_smooth() +` reads the same in every plot.
  Its Python rule flags a top-level `_` binding (gha#3090).
  It parses each `{python}` chunk by itself with `ast`, and skips a chunk that does not parse.
  Measured 2026-12-27 over the `main` of ten notes repositories: 50 bindings in lds, 90 in dds, 5 in vcods, and 1 in pds, with none in the other six.
  Most of the ones in dds are `_ = torch.manual_seed(0)`, where a trailing `;` hides the value just as well.
