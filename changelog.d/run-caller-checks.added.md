- `content-checks/run-caller-checks.py` runs, before a push,
  every bundled check that a repository's own workflows call,
  with each caller's inputs, on the merge of the base and the branch.
  It lists the calls it cannot run (gha#2120, gha#2566).
