- `check-submodule-includes` now warns about a subfile that no page includes unless a caller sets `orphans: false`.
  It judges only the subfiles that a pull request edits or whose include it removes,
  and it skips a file with `outtake` in its path (gha#2404).
