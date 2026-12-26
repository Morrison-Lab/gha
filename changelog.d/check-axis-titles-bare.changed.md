- `check-axis-titles` also flags a plotly axis title given as a bare string in an R `list()`,
  such as `xaxis = list(title = "Horsepower")`,
  because plotly.js 3 and later do not show it
  ([#2337](https://github.com/Morrison-Lab/gha/issues/2337)).
  Write `title = list(text = "Horsepower")`.
