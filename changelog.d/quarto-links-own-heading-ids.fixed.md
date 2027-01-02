- **`check-fragments` on `check-quarto-links` reports a link to an id that only looks like a heading's.**
  A heading that sets its own id, such as `# Results {#sec-results}`, has no automatic id,
  but the check accepted a link to `#results` as well.
  It also accepted the text of a `#` comment in a code block as a heading.
  Point each newly reported link at the id that the heading sets
  ([gha#3451](https://github.com/Morrison-Lab/gha/issues/3451)).
