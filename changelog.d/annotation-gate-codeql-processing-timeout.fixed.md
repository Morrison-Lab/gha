- `annotation-gate` now allows the warning CodeQL's default setup emits when GitHub has not finished processing an uploaded analysis
  (`Timed out waiting for analysis to finish processing. Continuing.`).
  The upload succeeded, the `CodeQL` results check still reports any alert on its own,
  and a default-setup CodeQL run cannot be re-run,
  so the warning blocked a PR until a new commit landed (gha#2284).
