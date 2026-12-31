- `claude-code-review.yml` now asks the reviewer to check, for each estimator that a diff defines,
  whether the page says which principle the estimator comes from, such as maximum likelihood (gha#3348).
  A script cannot judge that.
  The guidance is part of the `lab-manual` input's text.
