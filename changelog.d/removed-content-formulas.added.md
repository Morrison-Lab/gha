- `check-removed-content`: also flag a formula, such as `H(t) = -log(S(t))`,
  that a pull request drops from a code comment or a plot label (gha#2841).
  `dropped-formula-ok: reason` in the pull request body allows it, and `formulas: false` turns the rule off.
