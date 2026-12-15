- `sync-shared-fragments.yml` and `open-sync-pr` print their status ("Vendoring from ...", "Opened PR: ...", "Updated existing PR: ...", "No changes to sync") as plain log lines instead of `::notice::` annotations,
  and the PR URL also goes to the step summary.
  A caller's annotation-gate failed on those notices,
  which turned lds `main` red after a scheduled sync.
