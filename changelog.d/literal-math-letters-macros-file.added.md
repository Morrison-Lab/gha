- `check-literal-math-letters` has a `macros-file` input:
  the message for a letter then lists the macros in that file that print it,
  with their meanings, instead of a fixed list of statistical roles (gha#2562).
  Its new `operators` input flags a bare operator letter, such as `H(p, q)`,
  and names the macros that print the operator (gha#2538).
