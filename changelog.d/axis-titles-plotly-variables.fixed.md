- **`check-axis-titles` reads plotly axis lists held in a variable** (gha#2237).
  A title in `ld3_xaxis <- list(title = "x1")` was not examined when the list was passed to `layout()` later,
  and neither was a `zaxis` title.
