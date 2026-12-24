# Notes: `check-number-sets`

## Design

- `check-number-sets/` (Python, stdlib only, from Ezra's approval of 2026-12-01 in the lds project) flags the natural numbers in math on a line a PR adds (`\mathbb{N}`, `\Bbb N`, `\mathbbm{N}`, `\mathds{N}`, `\Nat`, `\bbN`, `\N`, `\naturals`, with any script, so `\mathbb{N}_0` and `\mathbb{N}^*` too), the integers with a `+` script (`\mathbb{Z}^+`, `\bbZ_{+}`, `\mathbb{Z}^n_+`), and the double-struck N character anywhere outside code, and suggests `\nonnegints` or `\posints` from Morrison-Lab/macros, since sources disagree about whether those sets include 0.
  It also flags a spelled-out lower bound of 0 or 1 (`\mathbb{Z}_{\geq 0}`, `\bbZ_{>0}`), what the macros print.
  `check-macro-expansions` catches it too since gha#2263, but only warns by default.
  A line that defines a macro (`\def`, `\newcommand`, `\providecommand`) passes.
  Measured 2026-12-01 with `whole-tree: true`: 33 hits in mcs, 13 in macros (its notation comparison), 12 in mds, 4 in pds, 3 in psw, 2 in lds, 1 in sds, and none in rme.
  So it blocks by default (`fail: true`).
  The allow comment needs a reason: `<!-- check-number-sets: allow: <reason> -->`.
  It takes the same diff model as `check-index-parens` and its math spans from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CNS_` prefix.
