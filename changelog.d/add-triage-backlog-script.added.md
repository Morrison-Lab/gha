- **`triage-backlog/` holds the backlog triage script and its tests** (#1900).
  Both started as copies from `Morrison-Lab/ai-config`'s `scripts/`, and `triage-backlog/README.md` says which of them must stay identical.
  The script gives each open issue a priority (`P1`, `P2`, or `P3`) or proposes closing it.
  With `--apply --labels-only`, it adds labels and closes nothing.
  The reusable workflow that runs it comes in a later pull request.
