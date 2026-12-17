- `check-sources-record`'s example stub and reference page no longer tell a caller
  to add a seed `data/sources.csv` before wiring the check in.
  In diff mode the record is read only when a PR adds a page or edits it,
  so the first page PR adds the record.
  Reviews of all six caller PRs read the old line as a skipped step.
