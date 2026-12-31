# Notes: `check-raw-operatorname`

## Design

- `check-raw-operatorname/` (Python, stdlib only, from Ezra's request of 2026-12-21 in the CSCI 201 project, after a review comment on Morrison-Lab/dsc#82 asked for a `\len` macro) flags a raw `\operatorname` or `\operatorname*` call in math on a line a PR adds, and asks for a named macro from Morrison-Lab/macros instead (`\len`, `\lenf{x}`), since notes repositories never define a macro locally.
  A longer command (`\operatornamewithlimits`), a macro definition line, code, comments, and front matter pass.
  Measured 2026-12-21 with `whole-tree: true`: 56 hits in mcs, 293 in dsc, 7 in csci201, and none in ifp or acc.
  The hits are many and each needs a library macro first, so they convert when edited.
  It takes the same diff model as `check-number-sets` and blocks by default (`fail: true`).
  The allow comment needs a reason: `<!-- check-raw-operatorname: allow: <reason> -->`.
  It takes its math spans from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CRO_` prefix.
- **Names typed in a font** (2026-12-25, after Ezra asked on Morrison-Lab/rme#1800 whether raw math that has a macro is checked, gha#1159).
  `macros-file` gives the names: every macro whose body is one name in `\operatorname`, `\mathrm`, `\text`, or `\mathbb`, with at most a bracketed argument after it.
  `\text{Var}`, `\mathrm{RSS}`, and `\mathbb{E}` are then flagged with the macros that print them.
  A name the file does not define passes, because no macro can replace it.
  A lowercase name (`log`, `rank`) is a common word too, so it counts only when an argument follows it.
  A name that is a whole subscript or superscript is a label, and passes.
  A blackboard-bold letter is flagged with or without an argument, so `\mathbb{R}` is flagged when the file defines a macro for the reals.
  `\mathbb{N}` is left to `check-number-sets`, which asks for a different set.
  Measured 2026-12-25 with `whole-tree: true` on rme: 108 hits, 69 of them `RSS`, and no false one among the hits read.
- **A transpose typed by hand** (2026-12-31, the `^\top` form of gha#1159).
  `^\top` and `^{\top}` are flagged when the macros file has a one-argument macro whose body ends in that mark (`\tp`, `\pt`).
  `^T` passes: it can also be the last time step of a sum or a product, as `^{T}` is in dds's recurrent network subfiles.
  `^{-\top}` passes too, because no macro prints an inverse transpose.
  `^{\!\top}` and `^{\,\top}` pass: the author chose that spacing, and `\tp` would change it.
  Counted 2026-12-31 over the `.qmd` files of lds, sds, mcs, rme, itds, acc, dds, dsc, and cie with `whole-tree: true`:
  100 in lds, 2 in acc, and none in the other seven.
  All 17 hits read were transposes.
- **A hat on a symbol with its own estimate macro** (2026-12-31, the hat forms of gha#1159).
  `\hat{\rate}` is flagged when the file defines `\erate` as `\est{\rate}`.
  The macro's name must be `\e` plus the symbol's name.
  `\decfn` prints `\hat{\logodds}` too, but it means the decision function.
  `\hrate` prints the same mark, but the macros library's CONTRIBUTING.md calls the `\e...` family the forward-looking one.
  The rule assumes the library's `\est` and `\Est`, which print `\hat` and `\widehat`, and does not read their definitions.
  The hat must match, so `\widehat{\rate}` passes: `\erate` would print a narrower mark.
  `\est{\rate}` passes, since it already goes through the library's estimator mark.
  Counted 2026-12-31 over the `.qmd` files on the main branches of lds, sds, mcs, dsc, itds, acc, cie, rme, dds, win, and pdv:
  36 in sds, 18 in rme, and none in the other nine.
  All 54 hits were read, and each one is an estimate of the symbol under the hat.

## Tests

`check-raw-operatorname/tests/test_check_raw_operatorname.py` is a pytest suite over
the flagged forms (a braced name, the starred form, a single-character name, a command as the name, and inline and display math),
the unflagged ones (`\operatornamewithlimits`, a font name that no macros file defines, text outside math, and macro definition lines),
the names typed in a font (applied and bare lowercase names, labels, `\mathbb{N}`, a missing macros file),
a transpose typed by hand, and a hat on a symbol with its own estimate macro, each with the lookalikes that pass,
the skips (fences, spans, comments, front matter, and the allow comment, whose reason is required),
the diff scoping with moved lines, the skip with no base, the whole-tree mode,
`main()`'s blocking default, its warn mode, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `raw-operatorname` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-raw-operatorname` calls over a staged page.
