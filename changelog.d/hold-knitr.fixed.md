- `preview` and `quarto-publish` install knitr 1.52 over a knitr that stops the
  render on a Python chunk that shows nothing, as knitr 1.53 does (gha#2733).
  They try such a chunk first, so nothing changes with a knitr that works.
  With `use-renv: true` the lockfile decides, so keep knitr at 1.52 there.
