- **New `check-slide-overflow` capability** (composite action +
  `check-slide-overflow.yml` reusable workflow).
  Triggered when the PR-preview build finishes,
  it opens each reveal.js deck in the build artifact in a headless browser
  and reports the slides taller than the frame,
  which a `scrollable: true` deck otherwise lets scroll unnoticed.
  It compares each deck with the published site on `gh-pages`,
  so only slides that newly overflow, or grew, are reported,
  and it posts them in one pull request comment.
  It warns by default (`fail: false`).
  Callers grant `contents: read`, `actions: read`, and `pull-requests: write`.
