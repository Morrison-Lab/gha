- **New `check-derivations` composite action and reusable workflow**, moved from Morrison-Lab/lds (lds#3523),
  check with SymPy that each step of a displayed derivation follows from the line before by the rules its justification names,
  and that every line is true under a simulated regression model.
  A subfile opts in with a `<subfile>.derivations.yml` sidecar; `notation` adds a caller's own macros and rules.
