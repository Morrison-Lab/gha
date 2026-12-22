- `report-main-failure.yml` keeps its issue open when an older run succeeds after a newer one has failed (gha#1892).
  It compares the run with the failures the issue already lists, so callers grant no new permission.
