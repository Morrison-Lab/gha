- `check-literal-math-letters` takes `roles: true`, which warns about a parameter written with a Latin letter
  ("the parameter `$w$`", gha#2336) and a prediction written with a model macro
  (`\hfx{\Predvar}` where `\predvalf{\Predvar}` belongs, gha#2328).
  It is off by default and never fails, since the notes repositories have not been measured.
