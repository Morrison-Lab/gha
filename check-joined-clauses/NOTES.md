# Notes: `check-joined-clauses`

## Design

- `check-joined-clauses/` (Python, stdlib only, Ezra's question of 2026-12-11 about a sentence on Morrison-Lab/csci201's home page) flags a prose sentence or list item that joins two statements with a semicolon outside brackets, with `min-words` (default 3) words on each side, since separate facts belong in separate sentences or a bullet list.
  It masks code, math, comments (multi-line ones too), front matter, headings, tables, link targets, attribute blocks, shortcodes, URLs, entities, and quotations.
  It takes the paragraph model of `check-hybrid-sentences` with list items split out, moved lines exempt, and skip-not-fall-back.
  Measured 2026-12-11 with `whole-tree: true`: 57 hits in csci201, 46 in mcs, 24 in ifp, 13 in dsc, and 4 in ccds, nearly all two independent clauses.
  Whether they are separate facts is the writer's judgment, so it is warn-only by default (`fail: false`), and its reference page holds the writer and reviewer instructions.
  The allow comment needs a reason: `<!-- joined-ok: <reason> -->`.
  It takes its git, diff, and file helpers from `check-common/diffscope.py` and its masking from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CJC_` prefix.
