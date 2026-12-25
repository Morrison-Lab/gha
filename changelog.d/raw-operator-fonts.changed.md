- **`check-raw-operatorname` also flags an operator name typed in a font**
  ([#1159](https://github.com/Morrison-Lab/gha/issues/1159)).
  When the macros file defines a macro that prints the name,
  `\text{Var}`, `\mathrm{RSS}`, and `\mathbb{E}` now fail a pull request that adds them.
  The new `macros-file` input names the file (`latex-macros/macros.qmd` by default).
- **`check-literal-math-letters`: the `operators` input takes lowercase letters too**,
  so `operators: 'f'` flags a bare `f(y)` and suggests `\pdf`.
