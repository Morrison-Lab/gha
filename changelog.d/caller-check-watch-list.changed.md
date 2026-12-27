- `check-caller-permissions` also fails when a caller of `report-main-failure.yml` leaves out a workflow that runs on `main`,
  or lists a name that no workflow has
  ([#3047](https://github.com/Morrison-Lab/gha/issues/3047)).
