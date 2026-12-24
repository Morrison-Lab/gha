# Notes: `check-function-graphs`

## Design

- `check-function-graphs/` (Python, stdlib only, gha#1838) flags a `#def-` div of a function of one or two scalar inputs with no graph inside it (psw#575).
  It imports `check-exm-figures`' figure test.
  That script loads `check-common` and `check-one-div-per-subfile`, so keep the four directories together.
