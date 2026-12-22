- **`per-file-formats` no longer warns about the `quarto inspect` failure it expects** (gha#2239).
  On a site with a symlink to itself, `quarto inspect` cannot follow nested includes that `quarto render` can,
  and one warning for each page failed the site's `annotation-gate`.
  That case is now a plain log line, and any other `quarto inspect` failure is still a warning.
