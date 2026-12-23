- `check-equation-renders`: the `static` engine now knows the macros that a page sets in `MathJax.tex.macros`.
  It reported each use of one as an undefined control sequence,
  which failed every site that defines its macros in a header script (#2706).
