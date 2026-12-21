- `claude-code-review`: `classify-review-verdict.sh` no longer reads
  "I did not re-check those lines" as leaving earlier findings unsettled.
  "Those" or "these" followed by a noun such as "lines", "files", or "macros"
  names that thing, not the earlier findings,
  so a CLEAN review that says it is no longer failed as
  `unsettled-prior-findings` (measured on Morrison-Lab/csci201#164).
  "I did not recheck those against the current head" still fails closed.
