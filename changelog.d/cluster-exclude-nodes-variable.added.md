- **The `CI_CLUSTER_EXCLUDE_NODES` variable keeps cluster jobs off the nodes it names** (gha#2312).
  The cluster jobs of `preview.yml`, `quarto-publish.yml`, `pkgdown.yml`, `r-cmd-check.yml`, and `test-coverage.yml` read it,
  so naming a bad node once, as an organization variable,
  covers every repository of that organization that can read the variable.
