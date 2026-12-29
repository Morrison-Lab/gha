# Notes: `check-macro-expansions`

## Design

- `check-macro-expansions/` (Python, stdlib only, gha#1218) flags math on a line a PR adds that spells out what a shared macro says, such as `\sum_{i=1}^n` for `\sumin`.
  It builds the table from the single-line definitions in the macros file whose body has at least four tokens and is not an alias, turns `#1` into a wildcard (a repeated `#1` must match itself), and reports one finding per expression with every macro that has it.
  A transpose product (`\tp` and two placeholders, such as `\soprod`, `\oprod`, `\tprod`) is kept at any size, takes braced arguments, and is not reported mid-product,
  and a body that is one call of a product (`\stprod`) is also read as that product's body (Ezra, 2026-11-20, pds#478).
  So is a body of two or more macros that the file itself defines, such as `\diffvpredvar`'s `\diff\vpredvar` (gha#2000).
  A lone font wrapper (`\mathcal{H}`) is never flagged, and `exclude` (default `hist`) drops a macro whose body is also ordinary notation.
  It takes its diff model and Markdown masking from `check-common`, takes its math spans from `check-common/mdmask.py` (`math_spans`, shared with `check-precedence-parens`), and its env vars use the `CME_` prefix.
  It takes its git, file, and path-ignore helpers from `check-common/diffscope.py` (gha#1856), so keep `check-common` beside `check-write-idiom`.
  `same_symbol_hits` reports two argument-free macros that print one symbol in one expression, such as `\Noise` and `\noise` (gha#3128).
  Run over the whole of eleven notes sites on 2026-12-28, it reported one theorem on pds and the exercise and solution beside it, and nothing else.
  `\devof` is never suggested (gha#3208), because its form `\paren{a - b}` cannot show that `b` is a reference value.
  That is a constant in the script, not a default of `exclude`: lds passes its own `exclude`, which replaces the default.
  `complement_hits` reports `\devof` with a first argument of `1` alone.
  On 2026-12-29, rme and lds used other numbers as observed values, as in `\devof{40}{...}` for an age minus the mean age, so those pass.
  Of the 68 calls with a `1` there, three in rme's Cox and exponential regression examples subtract from an observed covariate value of 1, and need the `allow` comment when a pull request edits them.
  `\genent`, `\genentb`, `\genentc`, and `\genentd` are suggested only on a page whose math names their matrix (gha#3211).
  `for_page` drops the others from the table, one page at a time, and `MATRIX_OF_ENTRY` pairs each macro with its matrix.
  On 2026-12-29, over the whole of seven sites, all 20 `\genentd` suggestions on lads were matrix entries on a page that names $D$,
  and all 21 on rme were event counts on a page that does not.
  For the other three macros the rule removed 64 of 266 suggestions.
  About half of the 64 were real entries, on a page that names no matrix or in a file included from one that does.
  Measure a repository with `whole-tree: true` before turning `fail` on, and fix or mark the existing hits (`<!-- check-macro-expansions: allow: <reason> -->`) first.
