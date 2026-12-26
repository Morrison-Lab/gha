- **`lint-markdown`: `markdownlint-cli2` 0.25.0, up from 0.23.0** (gha#2959).
  The packages of the old version had 4 high-severity vulnerabilities, which let a crafted file keep the linter busy.
  Over the Markdown of 31 lab repositories, both versions report the same problems.
  Dependabot now updates the packages of `lint-markdown`, `lint-qmd`, and `check-accessibility`.
