- `check-derivations` fails a step that adds and subtracts a term the line before does not hold, whatever its justification says, and refuses "adding and subtracting" as a justification, which it used to accept as plain algebra.
  A rule's new `refuse:` key names a justification no step may cite.
- `check-avoided-words` warns on `add and subtract`, `adding and subtracting`, `subtract and add`, or `adding zero in the form` on an added line, for pages with no derivation sidecar.
  Both follow psw's "Start from the side that simplifies" (Ezra, 2026-12-02).
