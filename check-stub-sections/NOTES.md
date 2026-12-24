# Notes: `check-stub-sections`

## Design

- `check-stub-sections/` (Python, stdlib only, gha#2423, from Ezra's question of 2026-12-11 about the stub sections left on Morrison-Lab/lds's linear regression page) flags a heading whose short body says only, sentence by sentence, that its content moved to or is on another page.
  A section runs to the next heading of any level, outside fences, comments, and divs; a body with a fence, div, list, table, image, or include, or more than eight text lines, is not a stub.
  Measured 2026-12-11 with `whole-tree: true`: 11 hits in lds, and none in psw or mds.
  It takes the diff model of `check-lone-subfloats` (a section is reported when a PR adds any of its lines, moved lines are exempt, and a missing base skips rather than falling back) and blocks by default (`fail: true`).
  It takes its fence, div, and comment parsing from `check-one-div-per-subfile` and its git helpers from `check-common/diffscope.py`, so keep the three directories together.
  The allow comment needs a reason: `<!-- check-stub-sections: allow: <reason> -->`.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CSS_` prefix.
