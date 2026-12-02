- **`check-index-parens`**
  ([#2224](https://github.com/Morrison-Lab/gha/issues/2224)):
  add a diff-scoped composite action and reusable workflow
  that fails a pull request that adds an observation index written in parentheses,
  such as `y_{(i)}`, `\hat{y}(i)`, or `\modmemf{i}`,
  and suggests a plain subscript, `y_i`,
  keeping parentheses for a function's input, as in `\hat{y}(x_i)`.
  Parenthesized superscripts, functions of an integer such as `f(i)`,
  and the indices `k` and `n` (order statistics) pass.
  Only lines a PR adds count, so existing pages never block.
