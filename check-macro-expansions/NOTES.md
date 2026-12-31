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
  The table never suggests `\devof` (gha#3208), because its form `\paren{a - b}` cannot show that `b` is a reference value.
  That is a constant in the script, not a default of `exclude`: lds passes its own `exclude`, which replaces the default.
  `complement_hits` reports `\devof` with a first argument of `1` alone.
  On 2026-12-29, rme and lds used other numbers as observed values, as in `\devof{40}{...}` for an age minus the mean age, so those pass.
  Of the 68 calls with a `1` there, three in rme's Cox and exponential regression examples subtract from an observed covariate value of 1, and need the `allow` comment when a pull request edits them.
  `deviation_hits` suggests `\devof` for a squared difference in a div that links the definition of a deviation (gha#3309).
  It reads the outermost div, because a proof inside a result often holds the formula while the result holds the link or the symbol.
  It finds the macros that pass a div by expanding the macros file down to the deviation, error, and noise symbols, so a new residual macro needs no edit here.
  Any use of the noise symbol passes a div, although some such divs on lds and rme also write out a real deviation:
  the check cannot tell which difference the symbol stands for.
  On 2026-12-31, over 20 lab sites, 117 files linked a deviation, and the rule found 2 formulas, both real: one in lds and one in rme.
  Only a changed formula line is reported, so a link added beside an old formula is not.
  `\genentd` is suggested only in a file whose math names its matrix, `\matr{D}` (gha#3211).
  `for_file` drops the macro from the table for a file that does not.
  On 2026-12-29, over the whole of lads, all 20 suggestions were matrix entries in a file that names `\matr{D}`.
  Over the whole of rme, all 21 were event counts in a file that does not.
  `\genent`, `\genentb`, and `\genentc` have no such rule.
  Over lads, pds, mcs, mds, rme, lds, and psw, the rule would have removed 60 suggestions, most of them real matrix entries.
  Measure a repository with `whole-tree: true` before turning `fail` on, and fix or mark the existing hits (`<!-- check-macro-expansions: allow: <reason> -->`) first.
- `_matches` tries a greedy match that runs past its script again, on the text up to the end of that script (gha#3215).
  So the check finds the entry in `a_{ij} x_j`, and the one in `b_k b_{ij}`.
  A body that goes on after a script with two placeholders would not get that second try;
  the macros file had none on 2026-12-29.
  Over lads, pds, mcs, mds, rme, lds, sds, and psw that day, the change added 39 suggestions (35 in lads) and removed none.
- A match ends at its last token, so `_quoted` adds the closing braces of the groups that the match opens (gha#3223).
  A warning then quotes `b_{ij}`, not `b_{ij`.
  The match itself stays as it is, because overlapping matches are compared by length,
  and a longer match could change which macro is reported.
  A match that stops in the middle of a group still quotes an open brace:
  `\E{Y \mid X=x}` is quoted as `\E{Y \mid X`.
- `_cuts_a_script` drops a match that stops inside a braced script that goes on (gha#3225).
  `\invn` prints `x^{-1}`, so it was a wrong suggestion for `x^{-1/2}`, and `\sumin` was one for `\sum_{i=1}^{n-1}`.
  A body that ends with a placeholder it uses once is exempt, because the argument can be the whole script:
  `\sumto{i}{n-1}` is right for that same sum.
  Another kind of group that goes on, as in `\E{Y \mid X=x}`, is not checked, because the macro still fits.
  Over lads, mcs, mds, pds, psw, rme, sds, and macros on 2026-12-29, the change removed 15 suggestions of `\invn`
  and two of `\sumin` and `\sumn`, all of them wrong, and added none.
  A script of two indices is the exception to that exemption (gha#3228):
  a comma or dots after the second index mean a third one,
  so `\genent` is not suggested for `a_{i_1 i_2 \cdots i_k}`.
  Letters alone cannot show it, because `jk` in `a_{ijk}` can be one index, a product, so that entry is still reported.
  Over the whole of lads, pds, mcs, mds, rme, lds, sds, and psw on 2026-12-29,
  this removed one suggestion (that entry, in lads) and added none.
