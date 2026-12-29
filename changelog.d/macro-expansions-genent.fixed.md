- `check-macro-expansions` suggests `\genent`, `\genentb`, `\genentc`, or `\genentd` only on a page whose math names the matrix, such as `\matr{D}` for `\genentd`.
  It no longer asks for `\genentd` on an event count such as `d_{gi}` (gha#3211).
  A script that holds one macro with its argument, such as `c_{\clusterassignf{x}}`, is no longer read as two indices.
