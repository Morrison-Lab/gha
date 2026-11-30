- `check-code-fold` now reads the `//|` option lines of an `{ojs}` chunk.
  It read only `#|` lines,
  so it reported every new OJS chunk as folding with no `code-summary`,
  even one that set `code-summary` or `echo: false`.
