- **`check-figure-placement` no longer counts a chunk the page only shows** (#2988).
  A `#| label: fig-…` line counts only in a chunk Quarto runs, such as `{r}`.
  A sample chunk, inside a longer fence or opened with `{{r}}`, is not a figure.
