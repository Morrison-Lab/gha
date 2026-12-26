- A file name, or a line of a file, can no longer add a workflow command to the log
  through the output of actionlint, zizmor, Air, gitleaks, yamllint, {spelling}, or lychee (gha#2930, gha#2939).
  `check-secrets` and `spellcheck` also escape the names in their own annotations.
