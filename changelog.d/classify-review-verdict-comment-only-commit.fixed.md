- `classify-review-verdict.sh` no longer reads "no code changed" as a claim that a review saw no diff
  when the review data names the head commit as `commit_sha` and sets the new optional field `new_commits` to `NON_CODE`
  (gha#2871, seen on Morrison-Lab/lds#4310).
  The reviewer prompt and schema now describe that field.
  Every other no-diff phrase still fails closed,
  and so does "no code changed" in a review whose data does not declare both.
