- The freeze-recovery step that drops an unparsable `execute-results/*.json` now writes a plain log line instead of a `::notice::` annotation,
  so a caller whose annotation gate counts notices no longer fails on the recovery (gha#2577).
