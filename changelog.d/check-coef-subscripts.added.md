- **`check-coef-subscripts`** (#2322):
  add a diff-scoped composite action and reusable workflow
  that flags a coefficient with a number for its subscript when its covariate has a letter for a name,
  such as `\hcoef{1} w`, and asks for `\hcoef{w} w`.
  It warns by default, and only lines a PR adds count.
