- `check-quarto-links` now fails a link from a `.qmd` or `.Rmd` page to a file that Quarto never builds as a page,
  such as a `_`-prefixed subfile or a `partial-globs` match, and names the pages that include it (#2950).
