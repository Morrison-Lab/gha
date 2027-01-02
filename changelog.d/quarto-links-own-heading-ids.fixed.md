- **`check-fragments` on `check-quarto-links` reports a link to an automatic id that a heading lacks.**
  A heading that sets its own id, such as `# Results {#sec-results}`, has no automatic id,
  but the check accepted a link to `#results` as well.
  Point each newly reported link at the id that the heading sets
  ([gha#3451](https://github.com/Morrison-Lab/gha/issues/3451)).
