# Notes: `check-ojs-blocks`

## Design

- `check-ojs-blocks/` (Python, stdlib only, gha#2591, from Morrison-Lab/lds#2467) flags an unnamed block cell (`{ ... }` at the top level of an `{ojs}` chunk) that never returns or yields a value itself, since Quarto then prints `undefined` on the page.
  A `return` inside a nested function does not count, and neither does a bare `return`.
  A named cell and a chunk with `output`, `include`, or `eval` false pass.
  It reads the code with a small JavaScript tokenizer (strings, templates, regexes, and comments).
  Compared 2026-12-22 with `@observablehq/parser` 4.5 on 134 real chunks and about 3,500 generated ones: no difference.
  It loads `check-write-idiom`'s engine like `check-chunk-options`, with `wants_scope` set, so keep `check-write-idiom` and `check-common` beside it.
  It blocks by default (`fail: true`).
  The allow comment needs a reason: `// check-ojs-blocks: allow: <reason>`.
  Its reference page holds the writer and reviewer instructions.
  Its env vars use the `COJ_` prefix.

## Tests

`check-ojs-blocks/tests/test_check_ojs_blocks.py` is a pytest suite over
the silent blocks (the lds#2467 cell, a `return` that belongs to a nested function, a bare `return`, and the word in a string, a comment, or a regex),
the cells that pass (named, returning, or yielding, and a function or class whose brace is on its own line),
the chunks that are not shown, the allow comment, whose reason is required,
the scope, `main()`'s exit code with `fail` on (the default) or off, and the defaults that the script, `action.yml`, and the reusable workflow must agree on.
CI runs it in the `ojs-blocks` job in `_selftest-content-checks.yml`, followed by real
`uses: ./check-ojs-blocks` calls over a staged page.
