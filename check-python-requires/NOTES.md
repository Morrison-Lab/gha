# Notes: `check-python-requires`

## Design

- `check-python-requires/` (Python, stdlib only, gha#2979, from Morrison-Lab/lads#43) flags an import in a `{python}` chunk when no R code of its page names the package in quotes.
  It judges each rendered page with its includes, since a subfile's import is covered by the page that shows it.
  Any quoted name in the R code counts, because about 100 of the lab's `py_require()` calls pass a variable and dds passes the names to a helper, `use_torch()`.
  Reading only the call would need R's evaluation rules.
  `packages.csv` holds the modules whose package has another name (`sklearn`), and the packages that a package brings along.
  Its `brings` column was read from each package's `requires_dist` on PyPI on 2026-12-26, and holds only the packages the pages are likely to import.
  A moved import is not exempt, unlike in most diff-scoped checks: `import matplotlib.pyplot as plt` is a common line, and deleting it on one page says nothing about another.
  A file or folder that starts with `_` is no page, so an unincluded one is skipped.
  Measured 2026-12-26 with `whole-tree: true`: no findings over lds, lads, vcods, mds, pds, sds, dds, and csci481, which hold about 1,800 imports.
  It blocks by default (`fail: true`).
  The allow comment needs a reason: `# check-python-requires: allow: <reason>`.
  Its reference page holds the writer and reviewer instructions.
  It takes its git helpers and include resolver from `check-common`, so keep that directory beside it.
  Its env vars use the `CPQ_` prefix.

## Tests

`check-python-requires/tests/test_check_python_requires.py` is a pytest suite.
It covers the lads#43 case and each way a page names a package: a call, a variable, a helper, a sourced script, and `.Rprofile`.
It covers the pages and chunks that are skipped, the package table, and the allow comment, whose reason is required.
It covers the scope: an added import, an added include, and a moved import.
It runs `main()` with `fail` on and off, and compares the defaults of the script, `action.yml`, and the reusable workflow.
CI runs it in the `python-requires` job in `_selftest-content-checks-2.yml`, followed by real
`uses: ./check-python-requires` calls over a staged page.
