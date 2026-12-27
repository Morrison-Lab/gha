- **New `check-pdf-margins` capability** (composite action +
  `check-pdf-margins.yml` reusable workflow).
  Triggered when the PR-preview build finishes,
  it reads where each word of each PDF handout in the build artifact sits
  and reports the lines that the edge of a page cuts off,
  which LaTeX lets through without failing the build.
  It compares each handout with the published site on `gh-pages`,
  so only newly cut-off lines are reported,
  and it posts them in one pull request comment.
  It warns by default (`fail: false`).
  Callers grant `contents: read`, `actions: read`, and `pull-requests: write`
  ([dds#186](https://github.com/Morrison-Lab/dds/issues/186)).
