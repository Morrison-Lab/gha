- **`check-base-r-tabs` warns when the languages of a tabset draw different random numbers.**
  R's and Python's generators differ, so a seed in each tab doesn't make them agree.
  The warning asks for SyncRNG or shared values, and never fails the run.
  Set `random-numbers: false` to turn it off (gha#2026).
