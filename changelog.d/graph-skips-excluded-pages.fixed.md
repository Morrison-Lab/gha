- **`build-dependency-graph` leaves out pages that the site does not publish**,
  the ones that the `render:` list of `_quarto.yml` or `_quarto-website.yml` excludes with `"!path.qmd"`.
  Graph boxes linked to such pages, which return 404, and listed each of their results twice
  ([gha#2866](https://github.com/Morrison-Lab/gha/issues/2866)).
