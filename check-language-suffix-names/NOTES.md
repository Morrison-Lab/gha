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

## Tests

`check-language-suffix-names/tests/test_check_language_suffix_names.py` is a pytest suite over
the flagged bindings in each language (assignment targets, tuple targets, annotated targets, augmented assignment, R's right assignment, loop variables, definitions, `as` targets, and walrus targets),
the forms that pass (uses, assignments to elements, assignments to attributes, keyword arguments, strings, comments, and a bare suffix),
which chunks are read (executable `{r}`, `{python}`, and `{julia}` chunks, not a plain fence), which scripts are read,
the allow comment, whose reason is required,
the diff scoping with moved lines, the skip with no base,
`main()`'s blocking default, its warn mode, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `language-suffix-names` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-language-suffix-names` calls over a staged page.
