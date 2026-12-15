- **`build-dependency-graph`: a Curvature slider on the site-wide and cross-site trees** (gha#2449).
  It runs from straight arrows (0) to the bend of earlier versions (1), at 0.3 by default,
  in the radial, rings, and layered layouts.
  Every other graph draws its arrows at the default, so they bend less than before.
  Consumers that vendor `dependency-graph.js` pick it up by copying the file again.
