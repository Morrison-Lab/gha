- `check-macro-expansions` no longer suggests `\devof` for a subtraction in parentheses, such as `\paren{\vx - \vy}`:
  the printed form cannot show that the second term is a reference value (gha#3208).
  It now reports a complement written as a deviation, `\devof{1}{\prob}`, and suggests `\paren{1 - \prob}`.
