- **`check-prose-symbols`**:
  add a diff-scoped composite action and reusable workflow
  that warns when a pull request names a mathematical quantity in prose,
  such as the prediction or the fitted model,
  with no symbol beside it in a definition or result div.
  Only lines a PR adds count, so existing pages never warn.
