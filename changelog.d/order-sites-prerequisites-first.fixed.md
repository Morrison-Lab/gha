- **The all-sites dependency tree lists each site after the sites it uses.**
  `dependency-graph.js` sorted sites in the order of the page's `data-json` list,
  so a layered-by-site tree could place a site above sites it builds on.
  It now orders them topologically by the cross-site edges of the loaded graphs.
