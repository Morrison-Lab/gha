# Notes: `check-nested-resource-callouts`

## Design

- `check-nested-resource-callouts/` (Python, stdlib only, gha#2470, from Ezra's question of 2026-12-15 about a Watch box inside `def-functional-programming` on Morrison-Lab/ifp's Pure Functions page) fails a `.videos` or `.reading` callout nested inside a div with an `#id`, since the callout then renders as part of the definition.
  It belongs in its own `_<stem>_videos.qmd` (or `_reading`) subfile, included right after the div it explains, as mcs and dsc lay it out.
  A wrapper with no id (`.content-visible`, `.panel-tabset`) is not a parent by itself.
  A callout is reported when a PR adds any line from its opening to its closing fence, moved lines are exempt, and a missing base skips rather than falling back.
  Measured 2026-12-15 with `whole-tree: true`: 14 hits in ifp before ifp#40 (all Watch boxes in definition, example, or remark divs), and none in mcs, dsc, ccds, or csci201, so it blocks by default (`fail: true`).
  The allow comment needs a reason, on the opening line or the line before: `<!-- check-nested-resource-callouts: allow: <reason> -->`.
  Its reference page holds the writer and reviewer instructions.
  It takes its git, diff, and file helpers from `check-common/diffscope.py` and its comment and code-span masking from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CNRC_` prefix.
