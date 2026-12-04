- **`check-mixed-macro-forms`**:
  add a diff-scoped composite action and reusable workflow
  that fails a pull request when a div or passage writes one quantity in two forms,
  such as the average fit as both `\avgfitf` and `\Epredvalf`,
  read from the macros library's `data/equivalent-forms.csv`.
  A line or display equation that uses both forms states the identity and passes.
