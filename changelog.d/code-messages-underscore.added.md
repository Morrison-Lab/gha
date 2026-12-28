- `check-code-messages` flags a top-level statement of a `{python}` chunk that binds `_`,
  such as `for _ in range(3):` or `_ = f(x)`, on a line a pull request adds.
  A global `_` makes every later matplotlib call on the page print its return value ([#3090](https://github.com/Morrison-Lab/gha/issues/3090)).
