- `opencode-code-review.yml` no longer credits a review to a commit it did not read (gha#2559).
  A dispatched run read the diff first and the PR's head commit second,
  so a push between the two put the new commit's name on a review of the old diff.
  It now reads the head first, and reads it again before posting.
  If the head moved, it posts a notice instead of the review, and `require-review` is skipped.
  New tests pin the commit that the prompt tells the model to name.
