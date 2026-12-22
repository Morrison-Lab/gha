- `opencode-code-review.yml` posts a review as failed when it states no verdict,
  or when it reads as clean with nothing behind it:
  no review-data block, empty or copied assessments, a cut diff,
  or no changed file named (gha#2558).
  A posted review now says how many of the changed files it names.
