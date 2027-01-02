# Notes: `check-language-suffix-names`

## Design

- `check-language-suffix-names/` (Python, stdlib only, from Morrison-Lab/lds#3152) flags a name ending in a language suffix (`_py`, `_r`, `_jl` by default) that a line a PR adds binds in a `{python}`, `{r}`, or `{julia}` chunk, or in an `.R`, `.py`, or `.jl` script a glob names.
  Ezra's rule (Morrison-Lab/lds#3146) is that a Python object takes the same name as its R counterpart, since each language keeps its own namespace.
  A binding is an assignment target, R's right assignment, a loop variable, a definition, a Python `as` target, or a walrus target;
  a use, an assignment to an element, an assignment to an attribute, a keyword argument, and a name in a string or a comment pass.
  A binding of a name the file already bound at the merge base passes too, so a new right-hand side for an existing name needs no allow comment, which students would see in the rendered code (Morrison-Lab/lds#3634).
  Only R names hold a dot, so `obj.x_py = 1` elsewhere is an attribute.
  It takes the same diff model as `check-r-head` (moved lines exempt, skip-not-fall-back, `whole-tree` on request), and it blocks by default (`fail: true`).
  The allow comment needs a reason: `# check-language-suffix-names: allow: <reason>`.
  It takes its git, diff, and file helpers from `check-common/diffscope.py` and its fence pattern and comment masking from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CLN_` prefix.
- `retired-names` (Morrison-Lab/psc#180) is a second rule over the same bindings, so it is an input here and not a check of its own.
  It is off by default, because this check blocks and `v3` slides by itself.
  The caller lists the words, because most symbols that the notes retired for one meaning still have another:
  `theta` was the precision and is still a generic parameter, and `epsilon` was the error and is still the noise.
  `phi` is the one word that the count supports.
  On 2027-01-02, `retired-names: phi` found 91 names over the `.qmd`, `.Rmd`, and `.md` files of 12 sites, and all 91 were read.
  84 hold a design vector, a design matrix, or a feature map, which the notes write as D since 2026-10-22.
  The other 7 hold a dropout rate or the loadings of a derived feature, which the notes still write as phi.
  The commits were acc fa92d01, cie 53179f8, itds ad3c4a7, lads cc9b434, lds d3a5a47c6, mcs 1e89566, mds 9fa5f0b, pds 3a982ce, rme a39b00f, sds c264eb5, vcods 99678f3, and win 07c4c57.
- A line inside an open `(` or `[` gives a keyword argument with `=`, not a binding.
  `persp()` takes an angle named `phi`, and plot code writes it on a line of its own.
  The script reads one line at a time, so it can misread a bracket in a multi-line string or after Julia's `A'` as open.
  A line that is indented no deeper than the one that opened the bracket therefore drops it,
  and such a misread cannot hide the statements after it at that depth.
  On the same sites this took the suffix rule from 674 findings to 671, and the 3 that left were call arguments.

## Tests

`check-language-suffix-names/tests/test_check_language_suffix_names.py` is a pytest suite over
the flagged bindings in each language (assignment targets, tuple targets, annotated targets, augmented assignment, R's right assignment, loop variables, definitions, `as` targets, and walrus targets),
the forms that pass (uses, assignments to elements, assignments to attributes, keyword arguments, strings, comments, and a bare suffix),
which chunks are read (executable `{r}`, `{python}`, and `{julia}` chunks, not a plain fence), which scripts are read,
the allow comment, whose reason is required,
the retired names (whole words in any case, off by default), the calls that span lines,
the diff scoping with moved lines, the skip with no base,
`main()`'s blocking default, its warn mode, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `language-suffix-names` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-language-suffix-names` calls over a staged page.
