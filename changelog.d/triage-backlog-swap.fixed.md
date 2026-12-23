- `triage-backlog` finishes a priority label swap that stopped halfway:
  a label that is already gone no longer stops the run,
  an override removes a second priority label,
  and without one the plan names the issue that carries two (gha#2636).
  It also drops pull requests from an `--input` file.
