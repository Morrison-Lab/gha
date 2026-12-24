# Notes: `check-raw-operatorname`

## Design

- `check-raw-operatorname/` (Python, stdlib only, from Ezra's request of 2026-12-21 in the CSCI 201 project, after a review comment on Morrison-Lab/dsc#82 asked for a `\len` macro) flags a raw `\operatorname` or `\operatorname*` call in math on a line a PR adds, and asks for a named macro from Morrison-Lab/macros instead (`\len`, `\lenf{x}`), since notes repositories never define a macro locally.
  A longer command (`\operatornamewithlimits`), `\mathrm{...}`, a macro definition line, code, comments, and front matter pass.
  Measured 2026-12-21 with `whole-tree: true`: 56 hits in mcs, 293 in dsc, 7 in csci201, and none in ifp or acc.
  The hits are many and each needs a library macro first, so they convert when edited.
  It takes the same diff model as `check-number-sets` and blocks by default (`fail: true`).
  The allow comment needs a reason: `<!-- check-raw-operatorname: allow: <reason> -->`.
  It takes its math spans from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CRO_` prefix.

## Tests

`check-raw-operatorname/tests/test_check_raw_operatorname.py` is a pytest suite over
the flagged forms (a braced name, the starred form, a single-character name, a command as the name, and inline and display math),
the unflagged ones (`\operatornamewithlimits`, `\mathrm{len}`, text outside math, and macro definition lines),
the skips (fences, spans, comments, front matter, and the allow comment, whose reason is required),
the diff scoping with moved lines, the skip with no base, the whole-tree mode,
`main()`'s blocking default, its warn mode, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `raw-operatorname` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-raw-operatorname` calls over a staged page.
