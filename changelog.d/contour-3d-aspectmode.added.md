- `check-contour-3d` fails a chunk that draws a plotly 3D scene and sets no `aspectmode`,
  since plotly's default can draw the box tall and thin (gha#1993).
  `aspect-fail: false` turns the failure into a warning,
  and `<!-- aspectmode-ok: reason -->` exempts a file.
