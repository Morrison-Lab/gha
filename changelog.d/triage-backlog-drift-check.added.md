- A new `triage-backlog-drift.yml` job fails a pull request that changes
  `triage-backlog/triage-backlog.py` unless ai-config's `scripts/triage-backlog.py`
  on main holds the same file, or the body links an open ai-config pull request
  whose head holds it.
  ai-config checked only its own side, so a change made in gha alone merged
  green and later blocked an ai-config pull request (gha#2862).
