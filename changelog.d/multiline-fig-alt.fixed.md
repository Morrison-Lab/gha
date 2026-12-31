- **`check-forward-crossrefs` and `check-term-links` no longer read a multi-line `fig-alt` as prose** (#3281).
  `check-forward-crossrefs` read a page line by line,
  so it skipped an image's attributes only when they sat on one line.
  `check-term-links` skipped attributes on several lines too,
  but not when the caption or the alt text held a bracket or brace.
  Both now skip the whole attribute block, up to a blank line.
