- `opencode-code-review.yml` now kills a hung CLI that ignores `SIGTERM`,
  30 seconds after asking it to stop,
  so the next model is tried instead of the job running to its time limit.
  A run that stops before it records an exit code is now reported in a pull request comment (gha#2734).
