- **`check-figure-placement` no longer counts a chunk the page only shows** (#2988).
  A `#| label: fig-…` line counts only in a chunk Quarto runs, such as `{r}`.
  A sample chunk is not a figure when a longer fence holds it or when `{{r}}` opens it.
