- **`check-equation-renders` now fails on a formula MathJax never typesets**
  (Morrison-Lab/lds#3980).
  A missing close brace swallows the `\]` that ends a display, so MathJax
  finds no formula there, inserts no error node, and leaves the raw TeX on
  the page, which the check passed.
  It now flags a `span.math` with no MathJax output inside it, on a page
  where MathJax ran.
  Measured 2026-12-13: it catches that defect in a local lds render, and
  finds none in 745 typeset formulas on lds's metrics page and its slides.
