- **`check-merge-drops` no longer reports a heading that a merge moved up a level** (#2845).
  A section that becomes its own page goes from `## T` to `# T`.
  The check compared the `#` marks too, so it reported the heading as dropped.
  A heading whose words survive only in a plain sentence is still reported.
