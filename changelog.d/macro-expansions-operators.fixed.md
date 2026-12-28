- **`check-macro-expansions` no longer reads an operator as a factor**
  (#3098).
  `\tp{\mA} \otimes \mB` is a Kronecker product,
  and the check reported it as `\tprod` or `\bform`.
  Relations, such as `\in`, and rows of dots are left out in the same way.
