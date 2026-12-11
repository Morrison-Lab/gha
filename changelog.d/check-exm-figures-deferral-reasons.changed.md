- **`check-exm-figures` no longer accepts a `no-figure` reason that defers to a figure elsewhere.**
  A reason such as "the contour-plot example of this section draws this fit's level lines"
  says the example could be drawn, so it now leaves the example flagged,
  and a figure named only inside an HTML comment no longer counts as the div's figure.
  The exemption stays for an example with nothing to plot.
  Diff-scoped as before, so only an example a pull request touches is reported
  (Morrison-Lab/lds `exm-hyperplane`, 2026-12-11).
