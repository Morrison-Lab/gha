- **`check-literal-math-letters` flags a bare `c` standing for a classification rule**
  (Ezra, 2026-12-06, after macros#490).
  It fires on a line that names a classification rule, a classifier, or a decision rule
  and has a standalone `c` or an applied `c(...)` in its math,
  with `\classrule` and `\classrulef{x}` as the suggested macros.
  It runs in every mode, `LML_LETTERS` included,
  and skips subscripts, superscripts, `c` inside a longer symbol, and text arguments.
