- **New `check-accessibility` capability** (composite action +
  `check-accessibility.yml` reusable workflow, gha#2543).
  Triggered when the PR-preview build finishes,
  it opens each page of the build artifact in a headless browser
  and runs axe-core on it with the WCAG 2.1 A and AA rules,
  once per theme when the caller names its theme key and themes.
  It compares each page with the published site on `gh-pages`,
  so only violations a pull request adds, or spreads to more elements,
  are reported, and it posts them in one pull request comment.
  It warns by default (`fail: false`).
  Callers grant `contents: read`, `actions: read`, and `pull-requests: write`.
- `check-slide-overflow` now takes its static server, table-cell escaping,
  and sticky-comment code from `check-common`, which it shares with
  `check-accessibility`.
