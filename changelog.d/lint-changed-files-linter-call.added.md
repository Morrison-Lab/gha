- `lint-changed-files`: new `linter-call` input (`auto`, `package`, or `dir`).
  Set it to `dir` so that the `changed-files` scope also lints the R chunks in
  the `.qmd` pages of a Quarto site that has a `DESCRIPTION`;
  the default is unchanged
  ([#2534](https://github.com/Morrison-Lab/gha/issues/2534)).
