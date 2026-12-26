- `check-macro-expansions` no longer reports `\powf` for a power inside a parenthesis, such as
  `\paren{p_k^2 + 1}`; the parenthesis has to close before the power (gha#2967).
