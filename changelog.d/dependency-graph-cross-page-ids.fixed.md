- `build-dependency-graph`: an `@id` or `#id` whose div is on another page of the site is now an edge to that page, as `cross-page-refs.lua` links it, instead of being dropped.
  On mcs this adds 185 edges the tree was missing (Morrison-Lab/mcs#292).
