- `check-derivations` no longer asks a step that cites a theorem to also cite the definitions that theorem is proved from.
  Since gha#2282 the definition-step rule followed every rule's `uses`,
  so citing pds's variance-shift theorem demanded the variance and deviation definitions,
  and `main`'s selftest went red on `test_variance_shift_drops_a_constant_only` (gha#2287).
  The rule now follows `uses` only out of a cited definition or restatement.
