- `check-unexplained-choices` with `model-settings: true` also warns about a number given to a model setting,
  such as `LogisticRegression(C=1e6)`, that the prose never explains (gha#1428).
  It is off by default and never fails the check.
