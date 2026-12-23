- **`check-contour-3d` flags a contour plot that some output format shows without its 3D plot** (#1824),
  such as a contour in a `when-format="pdf"` div and a surface in a `when-format="html"` one.
  It reads the `.content-visible`, `.content-hidden`, and `.hidden` divs around both plots and around their includes.
  Like the other contour findings, it is a warning unless `fail: true` is set.
