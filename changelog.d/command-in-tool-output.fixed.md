- A file name, or a line of a file, can no longer add a workflow command to the log
  through the output of actionlint, zizmor, Air, gitleaks, yamllint, {spelling}, or a cached lychee (gha#2930).
  `check-secrets` and `spellcheck` also escape the names in their own annotations.
  `check-links` is still open to this on a runner that cannot use the cached lychee (gha#2939).
