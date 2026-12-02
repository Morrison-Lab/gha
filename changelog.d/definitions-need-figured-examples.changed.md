- `check-function-graphs` now looks for the graph in the first example after a function definition, not inside the definition,
  and flags a function definition with no example after it.
  A graph inside the definition no longer satisfies it (Ezra, 2026-12-01: definitions need examples with figures).
- `check-geometric-figures` gains a `definitions` input:
  `all` requires every `#def-` div, not only a geometric term's, to be followed by an example with a figure.
  The default, `geometric`, keeps the old behavior.
