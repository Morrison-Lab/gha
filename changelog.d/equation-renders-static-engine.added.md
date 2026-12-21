- `check-equation-renders` gains an `engine` input, and moves to `@v3`.
  The new `static` engine parses each page's `span.math` formulas with MathJax's TeX input in Node, with no browser,
  and reports parse errors and undefined macros.
  `auto`, the default, picks it on a self-hosted runner, where the browser crawl used to be skipped with a notice,
  so self-hosted callers that move their pin to `@v3` get their equations checked
  ([#2108](https://github.com/Morrison-Lab/gha/issues/2108)).
  A caller still pinned at `@v2` keeps the old skip, and must not pass `engine`, which `@v2` does not declare.
