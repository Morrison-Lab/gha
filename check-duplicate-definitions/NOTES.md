# Notes: `check-duplicate-definitions`

## Design

- `check-duplicate-definitions/` (Python, stdlib only, gha#1994, from the Morrison-Lab/lds#3846 audit) flags a `#def-`, `#thm-`, `#lem-`, `#cor-`, or `#prp-` div a PR adds a line to when its id, or a name of the same kind (title term, alias, or a definition's bold term), already exists in another file of the repository or on a lab site named in `sites` (an error) or `warn-sites` (a warning).
  Sites are read from their published qwt `anchor-index.json`, whose v2 `xrefs` carry titles; an unreadable index is a warning, never a silent pass.
  A name holding math is not compared, and names are compared after dropping links, punctuation, and a plural `s`.
  Measured 2026-12-09 with `whole-tree: true` over lds with `sites: 'mcs mds pds sds'`: 104 findings, about 55 of them id matches with sds; the name matches read by hand mixed real duplicates (`def-training-set` and `def-training-data`) with homonyms such as "kernel" and "label".
  It takes the same diff model as `check-tree-lists`, with moved lines exempt and no fallback to the whole tree, and it blocks by default (`fail: true`).
  It takes its div and fence parsing from `check-one-div-per-subfile` and its git helpers from `check-common/diffscope.py`, so keep the three directories together.
  The escape comment needs a reason: `<!-- local-definition-ok: <how this one differs> -->`.
  Its env vars use the `CDD_` prefix.
