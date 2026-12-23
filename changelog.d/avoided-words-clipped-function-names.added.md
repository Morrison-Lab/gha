- `check-avoided-words` warns about a function named by its noun alone,
  as in `a minimizer of the loss` or `the cost is convex`,
  and asks for `the loss function` or `the cost function` (gha#2693).
  A paragraph that opens with the ❌ mark now passes this rule,
  the denial rule, and the function-name rule in full, not only on its first line.
