# Notes: `check-inline-examples`

## Design

- `check-inline-examples/` (Python, stdlib only, Ezra's question of 2026-12-11 about a "For example" paragraph at the end of a remark on Morrison-Lab/dsc's Relations page) flags an example marker ("for example", "for instance", "as an example", "e.g.") on a line a PR adds inside a div whose id prefix is in `prefixes` (default `def thm lem cor prp cnj rem`), since an example belongs in its own `#exm-` div.
  A div with no id takes the kind of the div around it, and a nested `#exm-`, `#exr-`, or `#fig-` div is not read.
  It reads divs and fences as `check-def-commentary` does, with moved lines exempt and skip-not-fall-back.
  Measured 2026-12-11 with `whole-tree: true`: 16 hits in mcs, 4 in dsc, 1 in ifp, 1 in ccds, and none in csci201, all examples inside a definition or remark.
  Whether a short aside deserves its own div is the writer's judgment, so it is warn-only by default (`fail: false`), and its reference page holds the writer and reviewer instructions.
  The allow comment needs a reason, on the line or the line before: `<!-- check-inline-examples: allow: <reason> -->`.
  It takes its git, diff, and file helpers from `check-common/diffscope.py` and its comment and code-span masking from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CIE_` prefix.
