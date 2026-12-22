- **`annotation-gate` now tells a copied check run from a new result**.
  When a workflow run is re-run, GitHub copies the gate's old check run into the new attempt
  and dates it when the re-run finished, so a red check about the replaced attempt read as a new failure.
  Each summary now opens with the time its gate ran and says how to recognize a copy.
  `backfill` and `repair-workflows` use that time when the check run completed more than 5 minutes after it,
  so such a copy no longer hides that a commit needs a new gate (gha#2216).
