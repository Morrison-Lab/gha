- `check-equation-renders` gains an `engine` input.
  The new `static` engine parses each page's `span.math` formulas with MathJax's TeX input in Node, with no browser,
  and reports parse errors and undefined macros.
  `auto`, the default, picks it on a self-hosted runner, where the browser crawl used to be skipped with a notice,
  so self-hosted callers at `@v3` now get their equations checked (#2108).
