- **`check-crossref-targets`** also flags a crossref inside a formula,
  such as `\text{(@eq-foo)}`, which Quarto prints as written ([#3238](https://github.com/Morrison-Lab/gha/issues/3238)).
  A document that loads qwx's `math-xrefs.lua` filter passes,
  since the filter turns the id into a numbered link.
