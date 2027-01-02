- **New `check-cross-site-cycles` action** (lds#4541).
  It fails when a link in a site's checkout closes a cycle of definitions or results through another notes site.
  A cycle that the sites' published graphs already have passes, so one site's cycle does not stop the other sites' pull requests.
  The `check-dependency-graph.yml` workflow will call it after the next `v3` slide.
