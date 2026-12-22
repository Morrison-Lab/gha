- Per-type suites (`check-quarto-website`, `check-quarto-book`, `check-quarto-manuscript`,
  `check-r-package`, `check-python-package`, and `check-repo-hygiene`) take `warn-only`,
  a list of checks that report without blocking.
  They also take `new-line-breaks-paths-ignore`,
  and, where the suite has the check, `ai-tells-paths-ignore`, `qmd-max-line-length`,
  and `quarto-links-check-fragments` (gha#2343).
