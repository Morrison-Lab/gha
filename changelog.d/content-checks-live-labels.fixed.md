- **`content-checks`: re-running a failed job now sees a label added after the run started (gha#3267).**
  The bundle took the labels from the event payload, which a re-run repeats,
  so a failure that `mixed-ok` or `size-exempt` lifts stayed on the commit until the next push.
  It now reads the current labels with the job token it already uses for the description.
  A private repository's token cannot read them, so there the event's labels are still used.
