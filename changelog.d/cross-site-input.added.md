- **`check-dependency-graph.yml` checks for cycles that cross sites** (lds#4541).
  It runs the `check-cross-site-cycles` action on the graph that it builds.
  Set `cross-site: false` to skip that step.
