- Each per-type suite compares a pull request with `HEAD^1` when the caller names no base,
  so `check-typos`, `check-new-line-breaks`, and the list-item splice check now run there instead of skipping (gha#2343).
  A suite caller can see new blocking findings on the lines a pull request adds;
  name a check in `warn-only` to keep it from blocking.
- `lint-markdown` logs its no-base skip of the splice check instead of warning,
  so an annotation gate no longer fails on scheduled runs (gha#2343).
- `lint-qmd`'s bundled config turns MD025 off,
  since a Quarto page has a YAML title and several level-1 sections (gha#2343).
