- **`check-tautological-equations` now flags two macros that print the same symbol in one equation** (#3128),
  such as `\Noise` and `\noise`, which both print an epsilon.
  Accents, primes, scripts, and a following parenthesis tell two uses apart,
  and macros for one concept (an alias, or a row of `synonyms.csv`) pass.
  Callers need no change, and `<!-- check-tautological-equations: allow -->` exempts an equation.
