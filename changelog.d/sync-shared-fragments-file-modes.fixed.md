- **`sync-shared-fragments.yml` keeps each vendored file's executable bit.**
  The raw contents API returns bytes only,
  so a script that is `100755` upstream was vendored as `100644`
  and its documented direct invocation failed with "Permission denied"
  (Morrison-Lab/mcsg#196).
  The workflow now reads the modes from one recursive tree of the source ref
  and sets each copy to match,
  and fails when that tree listing is truncated rather than guess.
  Callers pinned at `@v3` see a mode-only change on their next sync
  for any executable file they vendor
  ([gha#2400](https://github.com/Morrison-Lab/gha/issues/2400)).
