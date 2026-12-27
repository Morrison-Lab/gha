- **`check-links` no longer fails a pull request for a link it only moved,
  when the link's host is down** (#2993).
  A 5xx or an unreachable host on an added line is a warning
  when the merge base already holds the same link.
  The warning now says "on a link this change does not add",
  and `annotation-gate` allows both wordings.
