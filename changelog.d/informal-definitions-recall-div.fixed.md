- **`check-informal-definitions`**:
  stop warning about a definition restated in a recall div (`::: {.recall}`),
  such as an equation with `\eqdef`.
  The advice to move the equation into a `#def-` div
  would have made a second definition of the term
  ([#3338](https://github.com/Morrison-Lab/gha/issues/3338)).
  A closing fence of any length now closes the innermost div, as in Pandoc,
  so a `::::` div closed by `:::` no longer hides the rest of the page.
- **`check-informal-definitions`, `check-recall-links`**:
  recognize a div whose quoted title holds braces,
  such as `title="Recall: $\mathbb{R}$"`.
