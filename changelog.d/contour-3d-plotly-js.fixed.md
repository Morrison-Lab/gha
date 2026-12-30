- `check-contour-3d` now reads plotly figures written in JavaScript or Python.
  A surface drawn with `type: "surface"` in an Observable cell, or with `go.Surface`,
  counts as the 3D plot that a contour plot needs,
  and `type: "contour"` and `go.Contour` count as contour plots.
