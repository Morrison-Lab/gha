- **`check-undefined-notation`**:
  add a diff-scoped composite action and reusable workflow
  that fails a pull request that adds a use of a notation form
  (from the bundled `forms.csv` or a caller's `forms-file`)
  when no file in the repository introduces that form.
  A form on the right of a definition's `\eqdef` is used, not introduced.
  Only lines a PR adds count, so existing pages never block.
