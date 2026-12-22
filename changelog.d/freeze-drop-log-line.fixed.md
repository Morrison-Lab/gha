- The freeze-recovery steps that drop an unparsable `execute-results/*.json` or discard a whole restored freeze now write a plain log line instead of a `::notice::` annotation,
  so a caller whose annotation gate counts notices no longer fails on the recovery (gha#2577).
