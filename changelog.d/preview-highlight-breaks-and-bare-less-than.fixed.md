- `preview`: the change highlighter keeps a bare `<` in a changed paragraph, as in `a < b`,
  instead of dropping it from the preview
  ([#3060](https://github.com/Morrison-Lab/gha/issues/3060)).
  One mark now runs across a `<br>`, a `<wbr>`, or an HTML comment,
  so a changed math expression that holds one no longer shows as raw TeX
  ([#3059](https://github.com/Morrison-Lab/gha/issues/3059)).
