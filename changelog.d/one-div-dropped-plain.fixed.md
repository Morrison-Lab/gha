- **`check-one-div-per-subfile` no longer fails a consumer's annotation gate
  over a scope count** (#2537).
  Its count of glob matches that are not subfiles was printed as
  `::notice::`, so every PR that edited a section body under `_subfiles/`
  failed the gate with nothing to fix (Morrison-Lab/sds#742).
  The count is now plain log text.
