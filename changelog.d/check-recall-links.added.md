- **`check-recall-links`**:
  add a diff-scoped composite action and reusable workflow
  that fails a pull request touching a recall div (`::: {.recall}`)
  that links to no definition (`@def-x`, `@site:def-x`, or a link to `#def-`).
  Only recall divs a PR touches count, so existing pages never block.
