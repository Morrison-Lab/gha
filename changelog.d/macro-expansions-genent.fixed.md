- `check-macro-expansions` suggests `\genentd` only in a source file whose math names the matrix `\matr{D}`.
  In any other file, it no longer asks for `\genentd` on an event count such as `d_{gi}` (gha#3211).
  A script that holds one macro and its argument in braces, such as `c_{\clusterassignf{x}}`, is no longer read as two indices.
