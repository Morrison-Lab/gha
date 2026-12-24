# Notes: `check-r-head`

## Design

- `check-r-head/` (Python, stdlib only, gha#2122) flags an R statement that prints a dataset through `head()` in a data div:
  every `{r}` chunk of a file whose base name matches `data-files` (default `_dat-*`), and every `{r}` chunk inside a `#dat-` div.
  Ezra's rule (2026-11-19) is "just not to print data in data divs": `head()` anywhere else, or with its result assigned or used, is fine, <!-- check-avoided-words: allow -->
  because `df-print` decides how much of a printed data frame each format shows.
  It splits each chunk into top-level statements (brackets and braces open a statement, a trailing operator continues it, `;` splits it),
  and flags one whose last pipeline stage is `head`, or `print()` of it, unless the statement assigns.
  A statement is reported when a PR adds any of its lines.
  It takes the same diff model as `check-iterate-subscripts` (moved lines exempt, skip-not-fall-back), and it blocks by default (`fail: true`).
  It takes its git, diff, and file helpers from `check-common/diffscope.py` and its fence pattern and comment masking from `check-common/mdmask.py`, so keep `check-common` beside it.
  Its env vars use the `CRH_` prefix.

## Tests

`check-r-head/tests/test_check_r_head.py` is a pytest suite over
the printing forms (a call, a pipeline ending in `head`, or a `print()` wrapper),
the non-printing ones (assignments, uses nested in a call or piped on, braces, `.head()`, comments, and strings),
which chunks are read (R info strings, other engines, a longer fence, or an HTML comment),
which are in scope (a `_dat-*` file, a `#dat-` div, or a div nested in one),
the allow comment, whose reason is required,
the diff scoping (a statement counts when any of its lines is added, and moved lines are exempt),
`main()`'s blocking default, its warn mode, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
Seventeen mutations were confirmed to turn a named case red, each on a copy of the package,
including dropping the reason the allow comment needs, reading `%in%` as a pipe, never closing a div, and testing only the line that holds `head`.
CI runs it in the `r-head` job in `_selftest.yml`, followed by real
`uses: ./check-r-head` calls over a staged data subfile.
