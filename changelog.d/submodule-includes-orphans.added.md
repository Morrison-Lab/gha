- `check-submodule-includes` takes `orphans: true`, which warns about a subfile that no page includes,
  when a pull request edits it or removes its include (gha#2404).
  It is off by default and never fails.
