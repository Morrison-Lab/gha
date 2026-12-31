- `student-copy-render` can write, check, and render the student `.qmd` files
  inside its cluster job, with the new inputs `student-qmd-sources`,
  `student-qmd-output-dir`, and `student-qmd-options`.
  A runner that only submits jobs to the clusters then needs no Quarto of its own,
  where the separate `student-qmd` action does
  ([#2254](https://github.com/Morrison-Lab/gha/issues/2254)).
