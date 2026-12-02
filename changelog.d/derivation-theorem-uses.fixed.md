- `check-derivations` no longer asks a step that cites a theorem to also cite the definitions the theorem's proof uses.
  A definition reached through a definition's `uses` is still tested,
  so citing the variance still does not excuse expanding the deviation.
