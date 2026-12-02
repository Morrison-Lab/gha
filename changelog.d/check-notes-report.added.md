- Add the internal `check-notes-report` composite, the last step of the planned `check-notes.yml` bundle (gha#1367).
  It lists each bundled check step's `outcome` in the job summary,
  and fails when a check step failed or a named check has no step outcome.
  Its `result` output is `passed`, `failed`, or `missing`.
