# Notes: `check-nested-python-calls`

## Design

- `check-nested-python-calls/` (Python, stdlib only, gha#2434, from Ezra's nested-call rule of 2026-10-09 and Morrison-Lab/lds#3952) flags a call passed straight to another call, `f(g(x))`, in the `{python}` chunks of `.qmd` files, which `lms`'s `nested_call_linter()` does for R and Ruff does not do.
  It parses each chunk with `ast`, so a chunk Python cannot parse is not read.
  A method chain passes, and so does the argument of `print()` or `display()`, since R shows a value without a call around it.
  plotnine's `aes()` and polars' `pl.col()` pass as `aes()` does in R.
  A constructor counts, as `c(...)` does in the R rule.
  A call nested through an operator is not seen, as in `lms`.
  It loads `check-write-idiom`'s engine like `check-citation-locators`, with `wants_scope` set, so keep `check-write-idiom` and `check-common` beside it.
  Measured 2026-12-22 with `whole-tree: true`: 1,427 hits in lds, 36 in sds, 20 in rme, 10 in mds, 4 in pds, and none in mcs or psw.
  It reads only added lines, so it blocks by default (`fail: true`).
  The allow comment needs a reason: `# check-nested-python-calls: allow: <reason>`.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CNP_` prefix.

## Tests

`check-nested-python-calls/tests/test_check_nested_python_calls.py` is a pytest suite over
the nested forms (by position, by keyword, unpacked, and at each level),
the forms that pass, the fences that are not Python chunks,
the allow comment, whose reason is required, the scope,
`main()`'s exit code with `fail` on (the default) or off, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `nested-python-calls` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-nested-python-calls` calls over a staged page.
