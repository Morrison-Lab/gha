- `check-double-transposes`:
  add a blocking diff-scoped check (a composite action plus a reusable workflow).
  It expands the shared transpose macros (`\tp`, `\pt`, and the macros built on them)
  in math a pull request touches, and fails on a transpose applied to something
  that already ends in one, such as `\tp{\vdesign\pt{\vx_1}}`, `\tp{\tp{x}}`,
  `x^\top^\top`, or `x^{\top\top}`.
  Ezra asked for it on 2026-12-09, after the design-matrix definition in
  Morrison-Lab/lds rendered each row with two transpose marks,
  because `\pt{x}` prints `(x)^\top` rather than `(x)`.
  Its reference page carries the writer and reviewer instructions.
  `<!-- check-double-transposes: allow: <reason> -->` exempts a deliberate case.
