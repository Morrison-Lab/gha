- **`check-chunk-options`**
  (`check-chunk-options.yml`): flags a chunk option line (`#| fig-height: 3`)
  below the option block at the top of its chunk (gha#2498).
  knitr and Quarto read such a line as a comment and drop the option with no warning.
  It is diff-scoped, blocks by default, and `content-checks` runs it.
