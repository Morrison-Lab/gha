- `check-extra` has a fourth check, `docs` (`check-docs: true` in the reusable workflow, off by default).
  It runs roxygen2 and fails when `man/`, `NAMESPACE`, or `DESCRIPTION` changes,
  so eight R packages can drop their own copies of `R-check-docs.yml` (gha#1136).
  A change to the recorded roxygen2 version alone passes.
