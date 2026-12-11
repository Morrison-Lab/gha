- **`check-submodule-includes`**:
  add a composite action and reusable workflow, diff-scoped and blocking,
  that flags an `include` shortcode whose path resolves into a git submodule
  other than `latex-macros`,
  since the lab's notes sites link to each other's content
  rather than include it
  ([#2404](https://github.com/Morrison-Lab/gha/issues/2404)).
