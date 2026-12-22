- `annotation-gate` allows the notices that `check-accessibility` and `check-slide-overflow` print when they skip on a self-hosted runner,
  and the notices for a review that is not dispatched by policy (gha#2232).
- Routine messages, such as "All apt packages are already installed", are now plain log lines instead of notices, so they no longer fail the gate.
- A test fails on a new notice that the gate neither allows nor lists in `annotation-gate/gating-notices.csv`.
