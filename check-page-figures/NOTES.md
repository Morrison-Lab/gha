# Notes: `check-page-figures`

## Design

- `check-page-figures/` (Python, stdlib only, gha#2477, from Ezra's "we should be trying harder to add figures" of 2026-12-15 and psw's "Show each idea applied and in a figure") flags a page that holds at least `min-divs` (default 3) `#def-` and `#exm-` divs and no figure.
  A page is a file whose name does not start with `_`, read with its includes expanded through `build-dependency-graph`'s `expand_traced`, so keep that directory and `check-common` beside it.
  An image, a `#fig-` div, a chunk with a `fig-` label, a chunk with a caption or alt text, and a `{mermaid}` or `{dot}` chunk each count, and a reference to a figure elsewhere does not.
  A page is in scope when a PR adds a line to it or to a file it includes.
  Measured 2026-12-22 with `whole-tree: true`: 61 pages in 9 of 12 notes repositories, 24 of them in psw and 11 in mcs, many of them about writing or notation, so it is warn-only by default (`fail: false`).
  The allow comment needs a reason: `<!-- check-page-figures: allow: <reason> -->`.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CPF_` prefix.

## Tests

`check-page-figures/tests/test_check_page_figures.py` is a pytest suite over
each form of figure, the near misses, the div count,
the include expansion, the allow comment, whose reason is required,
the scope in throwaway git repos,
`main()`'s exit code with `fail` off (the default) or on, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `page-figures` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-page-figures` calls over a staged page.
