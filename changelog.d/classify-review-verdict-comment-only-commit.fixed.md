- `classify-review-verdict.sh` no longer reads "no code changed" as a claim that a review saw no diff
  when the review data sets the new optional field `new_commits` to `NON_CODE`
  and lists in `new_commits_read` one SHA for each unreviewed commit, the head among them
  (gha#2871, seen on Morrison-Lab/lds#4310).
  The reviewer prompt and schema now describe both fields.
  Every other no-diff phrase still fails closed,
  and so does "no code changed" in a review whose data does not declare both.
