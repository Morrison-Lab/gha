- **`check-raw-operatorname`**:
  add a diff-scoped composite action and reusable workflow
  that fails a pull request that adds a raw `\operatorname` call in math,
  such as `\operatorname{len}`,
  and asks for a named macro from the macros library instead (`\len`, `\lenf{x}`),
  since notes repositories never define a macro locally.
  Only lines a PR adds count, so existing pages never block.
