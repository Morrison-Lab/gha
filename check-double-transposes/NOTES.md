# Notes: `check-double-transposes`

## Design

- `check-double-transposes/` (Python, stdlib only, Ezra's question of 2026-12-09 about the design-matrix definition in Morrison-Lab/lds) fails on a transpose applied to something that already ends in a transpose, such as `\tp{\vdesign\pt{\vx_1}}`, where `\pt{x}` already prints `(x)^\top`, or `\tp{\tp{x}}`, `x^\top^\top`, and `x^{\top\top}`.
  It loads `check-tautological-equations` by path for its tokenizer, macros-file parser, expander, and equation splitter, so keep that directory and `check-common` beside it.
  It expands only the macros whose expansion prints a transpose mark, so its message quotes readable source, and enters a trailing group only when nothing visible closes it.
  It enters the argument of a one-argument macro whose body ends in that argument (`\matr`).
  It does not enter `\paren` or `\frac`, so `\tp{\paren{\tp{x}}}` passes.
  Measured 2026-12-09 with `whole-tree: true`: 3 hits in lds (the one definition), none in mds, pds, sds, mcs, rme, psw, pdv, or macros.
  It takes the same diff model as `check-tautological-equations` and blocks by default (`fail: true`).
  The allow comment needs a reason: `<!-- check-double-transposes: allow: <reason> -->`.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CDT_` prefix.
