- `content-checks/run-caller-checks.py` also runs a repository's `check-ai-tells` caller when `Rscript` is on the PATH,
  and says so when it is not (gha#2772).
- `check-ai-tells`: "trustworthy" is a tell only beside a math object, as in "the estimator is trustworthy",
  not in "pixels whose labels are trustworthy" (gha#2772).
