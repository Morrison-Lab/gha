- `check-quarto-website`, `check-quarto-book`, `check-quarto-manuscript`, `check-r-package`, `check-python-package`, and `check-repo-hygiene` have a new input, `workflows-dependabot-with-submodules`.
  When it is `true`, the workflow linter also audits Dependabot's file in a repository with submodules, as `dependabot-with-submodules` does for a caller of `lint-workflows.yml`.
  It is off by default, so no caller's check starts to fail ([gha#3374](https://github.com/Morrison-Lab/gha/issues/3374)).
