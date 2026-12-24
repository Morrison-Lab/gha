# Notes: `check-chunk-options`

## Design

- `check-chunk-options/` (Python, stdlib only, gha#2498, moved from Morrison-Lab/lds, lds#2956) flags an option line (`#|`, or the engine's own comment mark, such as `//|` in `{ojs}` and `--|` in `{sql}`) below the unbroken option block at the top of an executable chunk, which knitr and Quarto read as a comment, so the option is dropped with no warning.
  A chunk is reported when a PR adds any line from its opening fence to the option, since a comment added over an old option is what drops it, so the scanner sets `wants_scope`.
  In a `{racket}` chunk only a `#| key:` line counts, since `#| ... |#` is a Racket block comment.
  It loads `check-write-idiom`'s engine like `check-citation-locators`, so keep `check-write-idiom` and `check-common` beside it.
  It blocks by default (`fail: true`), because the defect is silent in the render.
  Measured 2026-12-22 with `whole-tree: true`: no hits in ten notes repositories.
  The allow comment needs a reason: `# check-chunk-options: allow: <reason>`.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `CCO_` prefix.

## Tests

`check-chunk-options/tests/test_check_chunk_options.py` is a pytest suite over
the dropped options (the lds#2920 chunk, and an option after code, a blank line, or a comment, in seven engines),
the chunks read in full and the fences that are not chunks, the allow comment, whose reason is required,
the scope (a comment added over an old option counts, and an untouched chunk does not),
`main()`'s exit code with `fail` on (the default) or off, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `chunk-options` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-chunk-options` calls over a staged page.
