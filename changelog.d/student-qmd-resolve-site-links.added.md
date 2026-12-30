- `student-qmd` has a new `resolve-site-links` input, on by default as before.
  Set it to `false` for files that a lab site renders with its own `cross-site-xrefs.lua` filter,
  as csci201 does with its lab pages.
  Links such as `[truth table](@mcs:def-truth-table)` then stay as written,
  so they still work when a label moves to another page (gha#3276).
