- **`check-term-links` now warns on a link that names only a kind of object** ([gha#3360](https://github.com/Morrison-Lab/gha/issues/3360)).
  The link text is "estimate", "estimator", "probability", or "model", and the target defines something more specific, as in `[model](#def-logistic-regression)`.
  Write that term in the link.
  The rule never fails the check, but a repository whose annotation gate counts warnings still stops on it, on the lines that a pull request adds.
