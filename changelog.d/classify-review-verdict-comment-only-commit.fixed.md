- `classify-review-verdict.sh` no longer reads "no code changed" as a claim that a review saw no diff
  when the review data sets the new optional field `new_commits` to `NON_CODE`
  and lists in `new_commits_read` exactly the unreviewed commits the workflow computed
  (gha#2871, seen on Morrison-Lab/lds#4310).
  `compute-incremental-range.sh` takes an optional sixth argument, a file it fills with those commits' SHAs
  only when it knows the range exactly,
  and `claude-code-review.yml` passes them to the gate as `UNREVIEWED_SHAS`.
  The reviewer prompt and schema now describe both fields.
  `check-review-execution.sh` takes both fields from the posted text's own payload,
  and the workflow passes it the same unreviewed count and SHAs,
  so a structured `CLEAN` is appended only when the text alone passes the gate.
  Such a review is still not a boundary for the next round's range.
  Every other no-diff phrase still fails closed,
  and so does "no code changed" in any other review.
