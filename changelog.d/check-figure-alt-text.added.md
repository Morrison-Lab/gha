- **`check-figure-alt-text`**:
  add a composite action and reusable workflow, diff-scoped and blocking,
  that flags a figure or image with no text alternative:
  a Markdown image with empty alt text, an `<img>` with no `alt`,
  or a figure chunk with no `fig-alt`
  (WCAG 2.1 SC 1.1.1, [gha#2510](https://github.com/Morrison-Lab/gha/issues/2510)).
